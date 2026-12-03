import base64
import io
import re
import uuid
from django.core.files.base import ContentFile

from apps.billing.models import PrescriptionImage

MAX_PRESCRIPTION_BYTES = 10 * 1024 * 1024  # 10 MB raw upload limit before server-side compression
MAX_IMAGE_EDGE = 1600
WEBP_QUALITY = 80

_DATA_URL_RE = re.compile(
    r'^data:(?P<mime>image/(?:jpeg|jpg|png|webp|gif)|application/pdf);base64,(?P<data>.+)$',
    re.IGNORECASE | re.DOTALL,
)

_EXT_MAP = {
    'image/jpeg': 'jpg',
    'image/jpg': 'jpg',
    'image/png': 'png',
    'image/webp': 'webp',
    'image/gif': 'gif',
    'application/pdf': 'pdf',
}


def _build_url(file_field, request=None):
    if not file_field:
        return None
    url = file_field.url
    if request is not None:
        return request.build_absolute_uri(url)
    return url


def deactivate_prescription_images(*, sale_invoice=None, draft_invoice=None):
    """Mark active prescription images inactive without deleting them (preserves audit history)."""
    qs = PrescriptionImage.objects.filter(is_active=True)
    if sale_invoice is not None:
        qs.filter(sale_invoice=sale_invoice).update(is_active=False)
    elif draft_invoice is not None:
        qs.filter(draft_invoice=draft_invoice).update(is_active=False)


def _optimize_image_bytes(raw_bytes: bytes, mime: str):
    """Auto-orient, downscale (>1600px), and re-encode raster images as WebP for small storage."""
    if mime == 'application/pdf':
        return raw_bytes, mime, 'pdf'
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ('RGB', 'RGBA'):
                img = img.convert('RGB')
            w, h = img.size
            if max(w, h) > MAX_IMAGE_EDGE:
                scale = MAX_IMAGE_EDGE / float(max(w, h))
                img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
            out = io.BytesIO()
            img.save(out, format='WEBP', quality=WEBP_QUALITY, method=4)
            optimized = out.getvalue()
            if optimized and len(optimized) < len(raw_bytes):
                return optimized, 'image/webp', 'webp'
    except Exception:
        pass
    return raw_bytes, mime, _EXT_MAP.get(mime, 'bin')


def save_prescription_data_url(
    outlet,
    data_url: str,
    *,
    sale_invoice=None,
    draft_invoice=None,
    uploaded_by=None,
    max_bytes: int = MAX_PRESCRIPTION_BYTES,
):
    """Decode a base64 data URL, optimize/compress it, and persist it as the active PrescriptionImage."""
    match = _DATA_URL_RE.match((data_url or '').strip())
    if not match:
        raise ValueError('Unsupported prescription file format. Upload JPEG, PNG, WEBP, GIF, or PDF.')

    mime = match.group('mime').lower()
    raw_b64 = match.group('data').strip()
    try:
        raw_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise ValueError('Invalid base64 prescription image data.') from exc

    if len(raw_bytes) > max_bytes:
        raise ValueError(f'Prescription file exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).')

    final_bytes, final_mime, ext = _optimize_image_bytes(raw_bytes, mime)

    deactivate_prescription_images(sale_invoice=sale_invoice, draft_invoice=draft_invoice)

    filename = f"rx_{uuid.uuid4().hex[:12]}.{ext}"
    return PrescriptionImage.objects.create(
        outlet=outlet,
        sale_invoice=sale_invoice,
        draft_invoice=draft_invoice,
        file=ContentFile(final_bytes, name=filename),
        mime_type=final_mime,
        is_active=True,
        uploaded_by=uploaded_by,
    )


def apply_prescription_image(outlet, payload: dict, *, sale_invoice=None, draft_invoice=None, uploaded_by=None):
    """Apply prescription image updates from a sale/draft payload without losing prior versions."""
    if not payload:
        return None

    data_url = payload.get('prescriptionImageUrl')
    if isinstance(data_url, str) and data_url.startswith('data:'):
        return save_prescription_data_url(
            outlet,
            data_url,
            sale_invoice=sale_invoice,
            draft_invoice=draft_invoice,
            uploaded_by=uploaded_by,
        )

    if payload.get('removePrescriptionImage'):
        deactivate_prescription_images(sale_invoice=sale_invoice, draft_invoice=draft_invoice)
    return None


def attach_draft_prescriptions_to_sale(draft_invoice, sale_invoice):
    """Link any PrescriptionImage rows from a finalized DraftInvoice onto the resulting SaleInvoice."""
    if draft_invoice is None or sale_invoice is None:
        return
    PrescriptionImage.objects.filter(draft_invoice=draft_invoice).update(sale_invoice=sale_invoice)


def serialize_prescription_images(*, sale_invoice=None, draft_invoice=None, request=None):
    """Return (active_url, history_list) for a SaleInvoice or DraftInvoice."""
    if sale_invoice is not None:
        imgs = list(sale_invoice.prescription_images.select_related('uploaded_by').all())
    elif draft_invoice is not None:
        imgs = list(draft_invoice.prescription_images.select_related('uploaded_by').all())
    else:
        return None, []

    active_url = None
    history = []
    for img in imgs:
        url = _build_url(img.file, request=request)
        if img.is_active and active_url is None:
            active_url = url
        history.append({
            'id': str(img.id),
            'url': url,
            'mimeType': img.mime_type,
            'isActive': img.is_active,
            'createdAt': img.created_at.isoformat() if img.created_at else None,
            'uploadedByName': img.uploaded_by.name if img.uploaded_by else None,
        })
    return active_url, history
