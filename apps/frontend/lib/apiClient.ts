import { computeCreditAging } from '@/lib/creditAging';
import {
    AuthResponse,
    ProductSearchResult,
    SaleInvoice,
    PaginatedResponse,
    CreditAccount,
    DashboardKPI,
    DashboardAlerts,
    CreatePurchasePayload,
    PurchaseInvoiceFull,
    DistributorLedgerEntry,
    AttendanceRecord,
} from '../types';
import { toast } from 'sonner';
import { mapAuthUser } from './authMapper';
import { PERMISSIONS_STALE_EVENT } from './sessionEvents';

const rawApiUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

export const API_URL = (() => {
    if (typeof window !== 'undefined' && window.location.hostname) {
        try {
            const u = new URL(rawApiUrl);
            if (window.location.hostname !== u.hostname && (u.hostname === 'localhost' || u.hostname === '127.0.0.1' || /^10\.|^192\.168\.|^172\./.test(u.hostname))) {
                u.hostname = window.location.hostname;
            }
            return u.toString().replace(/\/$/, '');
        } catch {
            return rawApiUrl;
        }
    }
    return rawApiUrl;
})();

if (!API_URL || !API_URL.startsWith('http')) {
    throw new Error(`CRITICAL: NEXT_PUBLIC_API_URL is unset or invalid. Currently: '${API_URL}'. Please check your .env files and Playwright configs.`);
}

let authToken: string | null = null;

export function getStoredToken(): string | null {
    if (authToken) return authToken;
    if (typeof document === 'undefined') return null;
    // Use substring to avoid splitting on '=' inside the JWT value itself
    const row = document.cookie.split('; ').find(r => r.startsWith('access_token='));
    return row ? row.substring('access_token='.length) : null;
}

export function getHeaders(includeAuth = true): HeadersInit {
    const headers: HeadersInit = { 'Content-Type': 'application/json' };
    if (includeAuth) {
        const token = getStoredToken();
        if (token) headers['Authorization'] = `Bearer ${token}`;
    }
    return headers;
}

function handle401() {
    authToken = null;
    if (typeof document !== 'undefined') {
        document.cookie = 'access_token=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;';
        document.cookie = 'mediflow_mock_auth=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;';
    }
    if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/login')) {
        window.location.href = '/login';
    }
}

export async function assertOk(response: Response): Promise<void> {
    if (response.ok) return;
    if (response.status === 401) handle401();
    // A 403 usually means this user's rights changed on the server: refresh them now instead of
    // leaving buttons on screen that will keep failing.
    if (response.status === 403 && typeof window !== 'undefined') {
        window.dispatchEvent(new Event(PERMISSIONS_STALE_EVENT));
    }
    
    let errorData;
    const text = await response.text();
    try {
        errorData = JSON.parse(text);
    } catch (e) {
        console.error(JSON.stringify({
            event: "API_ERROR",
            type: "NON_JSON_RESPONSE",
            status: response.status,
            url: response.url,
            bodySnippet: text.substring(0, 200)
        }));

        let message = `Server error (HTTP ${response.status}).`;
        if (response.status === 502) {
            message = 'Server is currently unreachable (502 Bad Gateway). Please try again later.';
        } else if (response.status === 503) {
            message = 'Server is temporarily unavailable (503 Service Unavailable). Please try again later.';
        } else if (response.status === 504) {
            message = 'Server request timed out (504 Gateway Timeout). Please try again later.';
        }

        throw { detail: message, status: response.status, isHtmlError: true };
    }

    if (errorData?.code === 'OTP_REQUIRED') {
        if (typeof window !== 'undefined') {
            toast.error('Taxpayer session expired. Please verify OTP.');
            window.location.href = '/gst/sandbox';
        }
    }

    throw errorData;
}

// Helper to set auth token (called after login)
export function setAuthToken(token: string) {
    authToken = token;
}

// Helper to clear auth token (called on logout)
export function clearAuthToken() {
    authToken = null;
}

// Real API implementations for endpoints we've built
const realAuthApi = {
    login: async (phone: string, password: string): Promise<AuthResponse> => {
        const response = await fetch(`${API_URL}/auth/login/`, {
            method: 'POST',
            headers: getHeaders(false),
            body: JSON.stringify({ phone, password }),
        });
        await assertOk(response);
        const data = await response.json();
        authToken = data.access;
        return {
            access: data.access,
            refresh: data.refresh,
            user: mapAuthUser(data.user),
        };
    },
    logout: async (): Promise<void> => {
        authToken = null;
    },
    switchOutlet: async (outletId: string): Promise<{ access: string; refresh: string; user: any }> => {
        const response = await fetch(`${API_URL}/auth/switch-outlet/`, {
            method: 'POST',
            headers: getHeaders(true),
            body: JSON.stringify({ outletId }),
        });
        await assertOk(response);
        const data = await response.json();
        authToken = data.access;
        return {
            access: data.access,
            refresh: data.refresh,
            user: mapAuthUser(data.user),
        };
    },
    refresh: async (refreshToken: string): Promise<{ access: string }> => {
        const response = await fetch(`${API_URL}/auth/refresh/`, {
            method: 'POST',
            headers: getHeaders(false),
            body: JSON.stringify({ refresh: refreshToken }),
        });
        await assertOk(response);
        const data = await response.json();
        authToken = data.access;
        return { access: data.access };
    },
    me: async (): Promise<any> => {
        const response = await fetch(`${API_URL}/auth/me/`, {
            headers: getHeaders(true),
        });
        await assertOk(response);
        const data = await response.json();
        return mapAuthUser(data);
    },
    changePin: async (currentPin: string, newPin: string) => {
        const response = await fetch(`${API_URL}/auth/me/pin/`, {
            method: 'PATCH',
            headers: getHeaders(),
            body: JSON.stringify({ currentPin, newPin }),
        });
        await assertOk(response);
        return response.json();
    }
};

const realSettingsApi = {
    getSettings: async (outletId: string) => {
        const response = await fetch(`${API_URL}/outlet/settings/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    updateSettings: async (outletId: string, payload: any) => {
        const response = await fetch(`${API_URL}/outlet/settings/`, {
            method: 'PATCH',
            headers: getHeaders(),
            body: JSON.stringify({ ...payload, outletId }),
        });
        await assertOk(response);
        return response.json();
    }
};

/** One /products/search/ (or /products/<id>/substitutes/) row -> ProductSearchResult. */
const mapProductSearchItem = (item: any) => ({
    id: item.id,
    name: item.name,
    composition: item.composition,
    manufacturer: item.manufacturer,
    category: item.category,
    drugType: item.drugType,
    scheduleType: item.scheduleType,
    hsnCode: item.hsnCode,
    gstRate: item.gstRate,
    packSize: item.packSize,
    packUnit: item.packUnit,
    packType: item.packType,
    allowsLoose: item.allowsLoose,

    barcode: item.barcode,
    substitute: item.substitute,
    matchedMrp: item.matchedMrp,
    isFridge: item.isFridge,
    isDiscontinued: item.isDiscontinued,
    imageUrl: item.imageUrl,
    mrp: item.mrp ?? 0,
    saleRate: item.saleRate ?? 0,
    outletProductId: item.outletProductId,
    totalStock: item.totalStock,
    stockDisplayText: item.stockDisplayText,
    nearestExpiry: item.nearestExpiry,
    isLowStock: item.isLowStock,
    batches: (item.batches || []).map((b: any) => {
        const mrp = Number(b.mrp ?? 0);
        const rawPtr = Number(b.ptr ?? b.ptr_rate ?? 0);
        const rawPts = Number(b.pts ?? b.pts_rate ?? 0);
        return {
            ...b,
            mrp,
            ptr: rawPtr,
            pts: rawPts,
        };
    }),
});

async function fetchWithTimeout(url: string, init: RequestInit & { signal?: AbortSignal }, timeoutMs = 8000): Promise<Response> {
    const controller = new AbortController();
    let timedOut = false;
    const onCallerAbort = () => controller.abort();
    if (init.signal) {
        if (init.signal.aborted) {
            controller.abort();
        } else {
            init.signal.addEventListener('abort', onCallerAbort, { once: true });
        }
    }
    const timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
    }, timeoutMs);
    try {
        return await fetch(url, { ...init, signal: controller.signal });
    } catch (err: any) {
        if (timedOut) {
            throw { detail: 'Search request timed out. Please try again.', status: 408 };
        }
        throw err;
    } finally {
        clearTimeout(timer);
        if (init.signal) {
            init.signal.removeEventListener('abort', onCallerAbort);
        }
    }
}

const realProductsApi = {
    search: async (q: string, outletId: string, context: 'purchase' | 'billing' | '' = 'purchase', signal?: AbortSignal): Promise<ProductSearchResult[]> => {
        // context=purchase → backend shows all active batches regardless of expiry
        // context=billing  → backend only shows non-expired batches (safe for selling)
        const contextParam = context ? `&context=${context}` : '';
        const response = await fetchWithTimeout(
            `${API_URL}/products/search/?q=${encodeURIComponent(q)}&outletId=${outletId}${contextParam}`,
            { headers: getHeaders(), signal }
        );
        await assertOk(response);
        const data = await response.json();
        return (data.data || []).map(mapProductSearchItem);
    },
    /** Other brands with the same salt(s) as `productId` (same strength / form first, in stock first). `reason: 'no_composition'` when the product has no salt recorded. */
    substitutes: async (productId: string, outletId: string, context: 'purchase' | 'billing' | '' = 'billing', signal?: AbortSignal): Promise<{ products: ProductSearchResult[]; reason?: string }> => {
        const contextParam = context ? `&context=${context}` : '';
        const response = await fetchWithTimeout(
            `${API_URL}/products/${productId}/substitutes/?outletId=${outletId}${contextParam}`,
            { headers: getHeaders(), signal }
        );
        await assertOk(response);
        const data = await response.json();
        return { products: (data.data || []).map(mapProductSearchItem), reason: data.reason };
    },
    /** Options for the Manufacturer / Composition boxes, from the catalogue (filler dropped, spellings merged, ranked). q may be empty: the most used. */
    suggest: async (field: import('@/types').SuggestField, q: string, signal?: AbortSignal, limit = 8): Promise<import('@/types').ProductSuggestion[]> => {
        const response = await fetch(
            `${API_URL}/products/suggestions/?field=${field}&q=${encodeURIComponent(q)}&limit=${limit}`,
            { headers: getHeaders(), signal }
        );
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    catalogSearch: async (q: string, outletId: string, signal?: AbortSignal): Promise<ProductSearchResult[]> => {
        const response = await fetchWithTimeout(
            `${API_URL}/products/catalog/search/?q=${encodeURIComponent(q)}&outletId=${outletId}`,
            { headers: getHeaders(), signal }
        );
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    create: async (payload: import('@/types').CreateProductPayload): Promise<ProductSearchResult> => {
        const response = await fetch(`${API_URL}/products/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const item = await response.json();
        return {
            id: item.id,
            name: item.name,
            composition: item.composition ?? '',
            manufacturer: item.manufacturer ?? '',
            category: item.category ?? '',
            drugType: item.drugType ?? 'allopathy',
            scheduleType: item.scheduleType ?? 'OTC',
            hsnCode: item.hsnCode,
            gstRate: item.gstRate,
            packSize: item.packSize,
            packUnit: item.packUnit,
            packType: item.packType ?? 'strip',
            allowsLoose: item.allowsLoose,
            isFridge: item.isFridge ?? false,
            isDiscontinued: item.isDiscontinued ?? false,
            mrp: item.mrp ?? 0,
            saleRate: item.saleRate ?? 0,
            outletProductId: item.outletProductId ?? item.id,
            totalStock: 0,
            stockDisplayText: "Out of stock",
            nearestExpiry: '2099-12-31',
            isLowStock: false,
            batches: [],
            hasStock: false,
            totalQtyStrips: 0,
            totalQtyLoose: 0,
        };
    },
    getStock: async (productId: string, outletId: string) => {
        const response = await fetch(
            `${API_URL}/inventory/?outletId=${outletId}&search=${productId}`,
            { headers: getHeaders() }
        );
        await assertOk(response);
        const data = await response.json();
        return Array.isArray(data) ? data : (data.data || []);
    },
    update: async (productId: string, payload: Partial<import('@/types').MasterProduct>): Promise<import('@/types').MasterProduct> => {
        const response = await fetch(`${API_URL}/products/${productId}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const item = await response.json();
        return {
            id: item.id,
            name: item.name,
            composition: item.composition ?? '',
            manufacturer: item.manufacturer ?? '',
            category: item.category ?? '',
            drugType: item.drugType ?? 'allopathy',
            scheduleType: item.scheduleType ?? 'OTC',
            hsnCode: item.hsnCode ?? '',
            gstRate: item.gstRate ?? 0,
            packSize: item.packSize ?? 1,
            packUnit: item.packUnit ?? '',
            packType: item.packType ?? 'strip',
            allowsLoose: item.allowsLoose,
            batchesUpdated: item.batchesUpdated,

            barcode: item.barcode,
            isFridge: item.isFridge ?? false,
            isDiscontinued: item.isDiscontinued ?? false,
            imageUrl: item.imageUrl,
            mrp: item.mrp ?? 0,
            saleRate: item.saleRate ?? 0,
            minQty: item.minQty,
            reorderQty: item.reorderQty,
        };
    },
};

const realInventoryApi = {
    getProductDetail: async (productId: string, outletId: string) => {
        const url = `${API_URL}/inventory/?outletId=${outletId}&productId=${productId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        const list: any[] = Array.isArray(data) ? data : (data.data || []);
        return list.find((p: any) => p.id === productId) || null;
    },
    getStock: async (outletId: string, filters?: any, signal?: AbortSignal) => {
        let url = `${API_URL}/inventory/?outletId=${outletId}`;
        if (filters?.search) url += `&search=${encodeURIComponent(filters.search)}`;
        if (filters?.scheduleType) url += `&scheduleType=${filters.scheduleType}`;
        if (filters?.lowStock) url += `&lowStock=true`;
        if (filters?.expiringSoon) url += `&expiringSoon=true`;
        if (filters?.sortBy) url += `&sortBy=${filters.sortBy}`;
        // the server reads `sortOrder`; this sent `order` (and the caller passes `sortOrder`), so a
        // descending sort was never asked for and the list always came back ascending
        const direction = filters?.sortOrder ?? filters?.order;
        if (direction) url += `&sortOrder=${direction}`;
        if (filters?.page) url += `&page=${filters.page}`;
        if (filters?.pageSize) url += `&pageSize=${filters.pageSize}`;

        // `signal` lets a caller cancel the request (leaving the Expiring / Low Stock tab stops the load)
        const response = await fetch(url, { headers: getHeaders(), signal });
        await assertOk(response);
        return response.json();
    },
    getBatches: async (productId: string, outletId: string) => {
        const response = await fetch(
            `${API_URL}/inventory/?outletId=${outletId}&search=${productId}`,
            { headers: getHeaders() }
        );
        await assertOk(response);
        const data = await response.json();
        return Array.isArray(data) ? data : (data.data || []);
    },
    getStockLedger: async (outletId: string, batchId?: string) => {
        let url = `${API_URL}/inventory/stockledger/?outletId=${outletId}`;
        if (batchId) url += `&batchId=${batchId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getExpiryReport: async (outletId: string) => {
        const response = await fetch(
            `${API_URL}/inventory/?outletId=${outletId}&expiringSoon=true`,
            { headers: getHeaders() }
        );
        await assertOk(response);
        return response.json();
    },
    getLowStock: async (outletId: string) => {
        const response = await fetch(
            `${API_URL}/inventory/?outletId=${outletId}&lowStock=true`,
            { headers: getHeaders() }
        );
        await assertOk(response);
        return response.json();
    },
    getAlerts: async (outletId: string) => {
        let url = `${API_URL}/inventory/alerts/`;
        if (outletId) url += `?outletId=${outletId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    adjustStock: async (payload: {
        batchId: string; type: string; qty: number; reason?: string; pin: string; outletId: string; adjustUnit?: 'strips' | 'loose';
    }) => {
        // The endpoint reads the outlet from the QUERY STRING (it was only in the body, so it was never found).
        const response = await fetch(`${API_URL}/inventory/adjust/?outletId=${encodeURIComponent(payload.outletId)}`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({
                batchId: payload.batchId,
                type: payload.type,
                qty: payload.qty,
                adjustUnit: payload.adjustUnit ?? 'strips',
                reason: payload.reason,
                pin: payload.pin,
                outletId: payload.outletId,
            }),
        });
        await assertOk(response);
        return response.json();
    },
    updateBatch: async (batchId: string, payload: any) => {
        const response = await fetch(`${API_URL}/batches/${batchId}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    }
};

const realSalesApi = {
    create: async (payload: any): Promise<SaleInvoice> => {
        const response = await fetch(`${API_URL}/sales/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const data = await response.json();
        return {
            ...data,
            saleType: data.saleType || data.sale_type,
            items: data.items ?? data.sale_items ?? data.saleItems ?? [],
        };
    },
    update: async (id: string, payload: any): Promise<SaleInvoice> => {
        const response = await fetch(`${API_URL}/sales/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const data = await response.json();
        return {
            ...data,
            saleType: data.saleType || data.sale_type,
            items: data.items ?? data.sale_items ?? data.saleItems ?? [],
        };
    },
    list: async (outletId: string, params?: any): Promise<PaginatedResponse<SaleInvoice>> => {
        let url = `${API_URL}/sales/?outletId=${outletId}`;
        if (params?.page) url += `&page=${params.page}`;
        if (params?.pageSize) url += `&pageSize=${params.pageSize}`;
        if (params?.startDate) url += `&startDate=${params.startDate}`;
        if (params?.endDate) url += `&endDate=${params.endDate}`;
        if (params?.search) url += `&search=${encodeURIComponent(params.search)}`;
        if (params?.customerId) url += `&customerId=${encodeURIComponent(params.customerId)}`;
        if (params?.includeItems) url += `&includeItems=true`;
        if (params?.doctorId) url += `&doctorId=${encodeURIComponent(params.doctorId)}`;
        if (params?.hospitalName) url += `&hospitalName=${encodeURIComponent(params.hospitalName)}`;
        if (params?.saleType && params.saleType !== 'ALL') url += `&saleType=${params.saleType}`;
        if (params?.paymentMode && params.paymentMode.toLowerCase() !== 'all') url += `&paymentMode=${encodeURIComponent(params.paymentMode)}`;
        if (params?.isModified) url += `&isModified=true`;
        if (params?.ordering) url += `&ordering=${encodeURIComponent(params.ordering)}`;

        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getById: async (id: string, outletId?: string): Promise<SaleInvoice> => {
        const url = outletId ? `${API_URL}/sales/${id}/?outletId=${outletId}` : `${API_URL}/sales/${id}/`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response); // Ensure 404/500 throws cleanly instead of crashing the invoice renderer
        const data = await response.json();
        return {
            ...data,
            saleType: data.saleType || data.sale_type,
            items: data.items ?? data.sale_items ?? data.saleItems ?? [],
        };
    },
    getPdf: async (id: string, outletId?: string): Promise<any> => {
        let url = `${API_URL}/sales/${id}/print/`;
        if (outletId) url += `?outletId=${outletId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    createReturn: async (payload: any): Promise<any> => {
        const response = await fetch(`${API_URL}/sales/return/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    listByCustomer: async (outletId: string, customerId: string): Promise<any> => {
        const url = `${API_URL}/sales/?outletId=${outletId}&customerId=${customerId}&pageSize=200&ordering=-invoice_date`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getLastRates: async (outletId: string, customerId: string, productIds: string[]): Promise<Record<string, { rate: number; discountPct: number; invoiceNo: string; invoiceDate?: string | null }>> => {
        if (!outletId || !customerId || productIds.length === 0) return {};
        const url = `${API_URL}/sales/last-rates/?outletId=${encodeURIComponent(outletId)}&customerId=${encodeURIComponent(customerId)}&productIds=${encodeURIComponent(productIds.join(','))}`;
        const response = await fetch(url, { headers: getHeaders() });
        if (!response.ok) return {};
        const data = await response.json();
        return data.data || {};
    },
    getItems: async (invoiceId: string): Promise<any> => {
        const response = await fetch(`${API_URL}/sales/${invoiceId}/items/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getSalesReturns: async (outletId: string, filters?: any): Promise<any> => {
        let url = `${API_URL}/sales/returns/?outletId=${outletId}`;
        if (filters?.from) url += `&from=${filters.from}`;
        if (filters?.to) url += `&to=${filters.to}`;
        if (filters?.customerId) url += `&customerId=${filters.customerId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getReturnById: async (id: string): Promise<any> => {
        const response = await fetch(`${API_URL}/sales/returns/${id}/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getReturnPdf: async (id: string): Promise<any> => {
        const response = await fetch(`${API_URL}/sales/returns/${id}/print/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    listQuotations: async (outletId: string): Promise<any> => {
        const response = await fetch(`${API_URL}/quotations/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        const json = await response.json();
        // DRF pagination returns { count, results, next, previous }; plain list returns an array.
        const items = Array.isArray(json) ? json : (json.results ?? json.data ?? []);
        return { data: items };
    },
    revise: async (id: string, payload: any): Promise<any> => {
        const response = await fetch(`${API_URL}/sales/${id}/revise/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const data = await response.json();
        return {
            ...data,
            items: data.items ?? data.sale_items ?? data.saleItems ?? [],
        };
    },
    // Quotations
    createQuotation: async (payload: any): Promise<any> => {
        const response = await fetch(`${API_URL}/quotations/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    updateQuotation: async (id: string, payload: any): Promise<any> => {
        const response = await fetch(`${API_URL}/quotations/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getQuotationById: async (id: string): Promise<any> => {
        const response = await fetch(`${API_URL}/quotations/${id}/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    convertQuotation: async (id: string, paymentPayload: any): Promise<any> => {
        const response = await fetch(`${API_URL}/quotations/${id}/convert/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(paymentPayload),
        });
        await assertOk(response);
        return response.json();
    }
};

const realCreditApi = {
    getAccountsList: async (outletId: string, filters?: any) => {
        let url = `${API_URL}/credit/?outletId=${outletId}&pageSize=500`;
        if (filters?.status && filters.status !== 'all') url += `&status=${filters.status}`;
        if (filters?.search) url += `&search=${encodeURIComponent(filters.search)}`;
        if (filters?.customerId) url += `&customerId=${encodeURIComponent(filters.customerId)}`;
        const response = await fetch(url, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        return Array.isArray(data) ? data : (data.data || []);
    },
    list: async (outletId: string) => {
        const response = await fetch(`${API_URL}/credit/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    getTransactions: async (accountId: string, outletId: string) => {
        const response = await fetch(`${API_URL}/credit/${accountId}/transactions/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getLedger: async (accountId: string) => {
        const response = await fetch(`${API_URL}/credit/${accountId}/ledger/`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    recordPayment: async (payload: any): Promise<CreditAccount> => {
        const response = await fetch(`${API_URL}/credit/payment/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({
                creditAccountId: payload.creditAccountId,
                outletId: payload.outletId,
                amount: payload.amount,
                mode: payload.mode,
                reference: payload.reference,
                notes: payload.notes,
                paymentDate: payload.paymentDate,
            }),
        });
        await assertOk(response);
        return response.json();
    },
    updateCreditLimit: async (customerId: string, newLimit: number, outletId?: string) => {
        const body: any = { creditLimit: newLimit };
        if (outletId) body.outletId = outletId;
        const response = await fetch(`${API_URL}/credit/${customerId}/limit/`, {
            method: 'PATCH',
            headers: getHeaders(),
            body: JSON.stringify(body),
        });
        await assertOk(response);
        return response.json();
    },
    getAgingSummary: async (outletId: string) => {
        const response = await fetch(`${API_URL}/credit/?outletId=${outletId}&pageSize=500`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        return computeCreditAging(data.data ?? []);
    },
    sendReminder: async (accountId: string, payload?: { channel?: string; message?: string }) => {
        const response = await fetch(`${API_URL}/credit/${accountId}/reminder/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload || {}),
        });
        await assertOk(response);
        return response.json();
    }
};

const realDashboardApi = {
    getDailySummary: async (outletId: string, date: string, startDate?: string, endDate?: string): Promise<DashboardKPI> => {
        let url = `${API_URL}/dashboard/daily/?outletId=${outletId}`;
        if (startDate && endDate) {
            url += `&startDate=${startDate}&endDate=${endDate}`;
        } else {
            url += `&date=${date}`;
        }
        const response = await fetch(
            url,
            { headers: getHeaders() }
        );
        await assertOk(response);
        const data = await response.json();
        // Backend sends totalQty/totalLoose/totalRevenue; the page uses qty/qtyLoose/revenue
        if (Array.isArray(data.topSellingItems)) {
            data.topSellingItems = data.topSellingItems.map((item: any) => ({
                ...item,
                qty:      item.qty      ?? item.totalQty      ?? 0,
                qtyLoose: item.qtyLoose ?? item.totalLoose    ?? 0,
                revenue:  item.revenue  ?? item.totalRevenue  ?? 0,
            }));
        }
        return data;
    },
};

const realStaffApi = {
    list: async (outletId: string) => {
        const response = await fetch(`${API_URL}/staff/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const json = await response.json();
        // Backend returns plain array; normalise so callers always get an array
        return Array.isArray(json) ? json : (json?.data ?? []);
    },
    lookupByPin: async (pin: string, outletId: string) => {
        const response = await fetch(`${API_URL}/staff/lookup-by-pin/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ pin, outletId }),
        });
        await assertOk(response);
        return response.json();
    },
    getPerformance: async (staffId: string, startDate: string, endDate: string) => {
        const params = new URLSearchParams({ startDate, endDate });
        const response = await fetch(`${API_URL}/staff/${staffId}/performance/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getLeaderboard: async (outletId: string, from?: string, to?: string) => {
        let url = `${API_URL}/staff/leaderboard/?outletId=${outletId}`;
        if (from) url += `&from=${from}`;
        if (to) url += `&to=${to}`;
        const response = await fetch(url, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const json = await response.json();
        // Backend returns { success: true, data: [] }; normalise to plain array
        return Array.isArray(json) ? json : (json?.data ?? []);
    },
    create: async (payload: any) => {
        const response = await fetch(`${API_URL}/staff/create/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    update: async (staffId: string, payload: any) => {
        const response = await fetch(`${API_URL}/staff/${staffId}/`, {
            method: 'PATCH',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    delete: async (staffId: string) => {
        const response = await fetch(`${API_URL}/staff/${staffId}/`, {
            method: 'DELETE',
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    }
};

const realPurchasesApi = {
    getOrders: async (outletId: string, filters?: { search?: string; distributorId?: string; startDate?: string; endDate?: string; status?: string }): Promise<any[]> => {
        let url = `${API_URL}/purchases/orders/?outletId=${outletId}`;
        if (filters?.distributorId && filters.distributorId !== 'ALL') {
            url += `&distributorId=${encodeURIComponent(filters.distributorId)}`;
        }
        if (filters?.startDate) {
            url += `&startDate=${encodeURIComponent(filters.startDate)}`;
        }
        if (filters?.endDate) {
            url += `&endDate=${encodeURIComponent(filters.endDate)}`;
        }
        if (filters?.status && filters.status !== 'ALL') {
            url += `&status=${encodeURIComponent(filters.status)}`;
        }
        if (filters?.search) {
            url += `&search=${encodeURIComponent(filters.search)}`;
        }
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.results || data || [];
    },
    getOrderSuggestions: async (outletId: string): Promise<any[]> => {
        const response = await fetch(`${API_URL}/purchases/orders/suggestions/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    bulkCreateOrders: async (payload: { outletId: string, items: any[] }) => {
        const response = await fetch(`${API_URL}/purchases/orders/bulk-create/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    list: async (outletId: string, filters?: any): Promise<PaginatedResponse<PurchaseInvoiceFull>> => {
        let url = `${API_URL}/purchases/?outletId=${outletId}`;
        if (filters?.distributorId) url += `&distributorId=${filters.distributorId}`;
        if (filters?.startDate) url += `&startDate=${filters.startDate}`;
        if (filters?.endDate) url += `&endDate=${filters.endDate}`;
        if (filters?.status) url += `&status=${filters.status}`;
        if (filters?.isModified) url += `&isModified=true`;
        if (filters?.search) url += `&search=${encodeURIComponent(filters.search)}`;
        if (filters?.page) url += `&page=${filters.page}`;
        if (filters?.pageSize) url += `&pageSize=${filters.pageSize}`;
        if (filters?.ordering) url += `&ordering=${encodeURIComponent(filters.ordering)}`;

        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getById: async (id: string, outletId?: string): Promise<PurchaseInvoiceFull> => {
        const query = outletId ? `?outletId=${outletId}` : '';
        const response = await fetch(`${API_URL}/purchases/${id}/${query}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    create: async (payload: CreatePurchasePayload): Promise<PurchaseInvoiceFull> => {
        const response = await fetch(`${API_URL}/purchases/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    update: async (id: string, payload: CreatePurchasePayload): Promise<PurchaseInvoiceFull> => {
        const response = await fetch(`${API_URL}/purchases/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    confirmDraft: async (id: string, payload: CreatePurchasePayload): Promise<PurchaseInvoiceFull> => {
        const response = await fetch(`${API_URL}/purchases/${id}/confirm/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    deleteDraft: async (id: string, outletId: string): Promise<void> => {
        const response = await fetch(`${API_URL}/purchases/${id}/?outletId=${outletId}`, {
            method: 'DELETE',
            headers: getHeaders(),
        });
        await assertOk(response);
        // Returns 204 No Content, so no json() parsing
    },
    createPurchase: async (payload: any): Promise<PurchaseInvoiceFull> => {
        return realPurchasesApi.create(payload);
    },
    recordPayment: async (payload: any) => {
        const response = await fetch(`${API_URL}/purchases/payments/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({
                distributorId: payload.distributorId,
                date: payload.date,
                totalAmount: payload.totalAmount,
                paymentMode: payload.paymentMode,
                referenceNo: payload.referenceNo,
                notes: payload.notes,
                allocations: payload.allocations,
                outletId: payload.outletId,
            }),
        });
        await assertOk(response);
        return response.json();
    },
    checkInvoice: async (outletId: string, invoiceNo: string, partyLedgerId: string): Promise<{ exists: boolean }> => {
        const url = `${API_URL}/purchases/check-invoice/?outletId=${outletId}&invoiceNo=${encodeURIComponent(invoiceNo)}&partyLedgerId=${partyLedgerId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    }
};

const realDistributorsApi = {
    list: async (outletId: string): Promise<any[]> => {
        const response = await fetch(`${API_URL}/purchases/distributors/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        return Array.isArray(data) ? data : (data.data || []);
    },
    getById: async (id: string) => {
        const response = await fetch(`${API_URL}/purchases/distributors/${id}/`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getLedger: async (distributorId: string): Promise<any> => {
        const response = await fetch(
            `${API_URL}/purchases/distributors/${distributorId}/ledger/`,
            { headers: getHeaders() }
        );
        await assertOk(response);
        const data = await response.json();
        // Backend returns { distributor, entries: [...], openingBalance, closingBalance }
        return data;
    },
    create: async (payload: any) => {
        const response = await fetch(`${API_URL}/purchases/distributors/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({
                outletId: payload.outletId,
                name: payload.name,
                gstin: payload.gstin,
                drugLicenseNo: payload.drugLicenseNo,
                phone: payload.phone,
                email: payload.email,
                address: payload.address,
                city: payload.city,
                state: payload.state,
                creditDays: payload.creditDays,
                openingBalance: payload.openingBalance,
                balanceType: payload.balanceType,
            }),
        });
        await assertOk(response);
        return response.json();
    },
    update: async (id: string, payload: any) => {
        const response = await fetch(`${API_URL}/purchases/distributors/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    }
};

export interface CustomerSummary {
    totalCustomers: number;
    chronicCount: number;
    withDuesCount: number;
    totalOutstanding: number;
}

// Every customer field the server accepts. These two calls used to copy nine of them by hand, so the state, the drug
// licence numbers and their expiry, email, gender, relationship and the family choices were dropped on the way:
// the form said "saved" and nothing had changed.
const CUSTOMER_FIELDS = [
    'name', 'phone', 'address', 'state', 'dob', 'gstin', 'email', 'isChronic', 'fixedDiscount', 'creditLimit',
    'dlNo20b', 'dlNo21b', 'dlExpiry', 'customerType', 'stateCode', 'gender', 'relationship',
] as const;
const CUSTOMER_CREATE_FIELDS = [...CUSTOMER_FIELDS, 'isFamilyAccount', 'accountHolderId'] as const;

/**
 * The request body for creating / editing a customer: only the fields the caller passed (the server leaves the rest
 * alone), and a field the form emptied (it arrives as `undefined`) goes as `null` so the server clears it.
 */
export function customerBody(payload: Record<string, unknown>, fields: readonly string[] = CUSTOMER_FIELDS) {
    const body: Record<string, unknown> = { outletId: payload.outletId };
    for (const field of fields) {
        if (field in payload) body[field] = payload[field] ?? null;
    }
    return body;
}

const realCustomersApi = {
    /** The Customers page's four numbers, computed by the server (each family account counted once). */
    getSummary: async (outletId: string, signal?: AbortSignal): Promise<CustomerSummary> => {
        const response = await fetch(`${API_URL}/customers/summary/?outletId=${outletId}`, { headers: getHeaders(), signal });
        await assertOk(response);
        return response.json();
    },
    list: async (outletId: string, filters?: any, signal?: AbortSignal): Promise<any> => {
        let url = `${API_URL}/customers/?outletId=${outletId}`;
        if (filters?.search) url += `&search=${encodeURIComponent(filters.search)}`;
        if (filters?.isChronic !== undefined) url += `&isChronic=${filters.isChronic}`;
        if (filters?.hasOutstanding !== undefined) url += `&hasOutstanding=${filters.hasOutstanding}`;
        if (filters?.page) url += `&page=${filters.page}`;
        if (filters?.pageSize) url += `&pageSize=${filters.pageSize}`;

        const response = await fetch(url, { headers: getHeaders(), signal });
        await assertOk(response);
        const data = await response.json();
        // Return the full paginated response so callers can access pagination.totalRecords
        return data;
    },
    getById: async (id: string) => {
        const response = await fetch(`${API_URL}/customers/${id}/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getPurchaseHistory: async (customerId: string, outletId?: string) => {
        let url = `${API_URL}/customers/${customerId}/purchase-history/`;
        if (outletId) url += `?outletId=${outletId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getRefillAlerts: async (outletId: string) => {
        const response = await fetch(`${API_URL}/customers/refill-alerts/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getChronicMedicines: async (customerId: string) => {
        const response = await fetch(`${API_URL}/customers/${customerId}/chronic-medicines/`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    create: async (payload: any) => {
        const response = await fetch(`${API_URL}/customers/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(customerBody(payload, CUSTOMER_CREATE_FIELDS)),
        });
        await assertOk(response);
        return response.json();
    },
    update: async (id: string, payload: any) => {
        const response = await fetch(`${API_URL}/customers/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(customerBody(payload, CUSTOMER_FIELDS)),
        });
        await assertOk(response);
        return response.json();
    },
    getDoctors: async (outletId: string) => {
        const response = await fetch(`${API_URL}/doctors/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    createDoctor: async (payload: any) => {
        const response = await fetch(`${API_URL}/doctors/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    }
};

const realAttendanceApi = {
    getMonthlyRecords: async (outletId: string, staffId: string, month: string) => {
        let url = `${API_URL}/attendance/?outletId=${outletId}&month=${month}`;
        if (staffId) url += `&staffId=${staffId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getTodayRecords: async (outletId: string) => {
        const response = await fetch(`${API_URL}/attendance/today/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getMonthlySummaries: async (outletId: string, _staffId: string, month: string) => {
        const response = await fetch(`${API_URL}/attendance/summary/?outletId=${outletId}&month=${month}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    checkIn: async (payload: any): Promise<AttendanceRecord> => {
        const response = await fetch(`${API_URL}/attendance/check-in/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({
                outletId: payload.outletId,
                staffId: payload.staffId,
                type: payload.type,
                photoBase64: payload.photoBase64 ?? null,
                latitude: payload.latitude ?? null,
                longitude: payload.longitude ?? null,
            }),
        });
        await assertOk(response);
        return response.json();
    },
    checkOut: async (payload: any): Promise<AttendanceRecord> => {
        const response = await fetch(`${API_URL}/attendance/check-in/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({
                outletId: payload.outletId,
                staffId: payload.staffId,
                type: 'check_out',
                photoBase64: payload.photoBase64 ?? null,
                latitude: payload.latitude ?? null,
                longitude: payload.longitude ?? null,
            }),
        });
        await assertOk(response);
        return response.json();
    },
    markManual: async (payload: any) => {
        const response = await fetch(`${API_URL}/attendance/manual/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getMyIp: async () => {
        const response = await fetch(`${API_URL}/attendance/my-ip/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    }
};

const realReportsApi = {

    lockGSTReport: async (outletId: string, payload: { reportType: 'GSTR1' | 'GSTR3B', from: string, to: string, reason?: string }) => {
        const response = await fetch(`${API_URL}/reports/gst/lock/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ ...payload, outletId })
        });
        await assertOk(response);
        return response.json();
    },
    unlockGSTReport: async (outletId: string, payload: { reportType: 'GSTR1' | 'GSTR3B', from: string, to: string, reason: string }) => {
        const response = await fetch(`${API_URL}/reports/gst/unlock/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ ...payload, outletId })
        });
        await assertOk(response);
        return response.json();
    },

    getSalesReport: async (outletId: string, filters: any) => {
        // If filters has date range, fetch reports for each day in range
        // Otherwise, just fetch for today
        const dates: string[] = [];
        if (filters?.from && filters?.to) {
            const currentDate = new Date(filters.from);
            const endDate = new Date(filters.to);
            while (currentDate <= endDate) {
                dates.push(currentDate.toISOString().split('T')[0]);
                currentDate.setDate(currentDate.getDate() + 1);
            }
        } else {
            dates.push(new Date().toISOString().split('T')[0]);
        }

        // Fetch report for each date and aggregate
        const allRows: any[] = [];
        const allChartData: any[] = [];

        for (const date of dates) {
            const response = await fetch(
                `${API_URL}/reports/sales/daily/?outletId=${outletId}&date=${date}`,
                { headers: getHeaders() }
            );
            await assertOk(response);
            const data = await response.json();
            if (data.rows) allRows.push(...data.rows);
            if (data.chartData) allChartData.push(...data.chartData);
        }

        // Calculate summary from aggregated rows
        const totalSales = allRows.reduce((sum: number, row: any) => sum + (row.totalSales || 0), 0);
        const totalBills = allRows.reduce((sum: number, row: any) => sum + (row.invoiceCount || 0), 0);
        const totalDiscount = allRows.reduce((sum: number, row: any) => sum + (row.totalDiscount || 0), 0);
        const totalTax = allRows.reduce((sum: number, row: any) => sum + (row.totalTax || 0), 0);

        return {
            rows: allRows,
            summary: [
                { label: 'Total Sales', value: `₹${totalSales.toLocaleString()}`, change: 0, trend: 'neutral' },
                { label: 'Total Bills', value: totalBills.toString(), change: 0, trend: 'neutral' },
                { label: 'Avg Bill Value', value: `₹${totalBills > 0 ? (totalSales / totalBills).toFixed(0) : 0}`, change: 0, trend: 'neutral' },
                { label: 'GST Collected', value: `₹${totalTax.toLocaleString()}`, change: 0, trend: 'neutral' },
                { label: 'Total Discount', value: `₹${totalDiscount.toLocaleString()}`, change: 0, trend: 'neutral' },
            ],
            chartData: allChartData,
        };
    },
    getGSTReport: async (outletId: string, filters: any) => {
        const params = new URLSearchParams({
            outletId,
            from: filters.from,
            to: filters.to,
        });
        const response = await fetch(`${API_URL}/reports/gst/gstr1/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getGSTR1Report: async (outletId: string, from_date: string, to_date: string) => {
        const params = new URLSearchParams({
            outletId,
            from: from_date,
            to: to_date,
        });
        const response = await fetch(`${API_URL}/reports/gst/gstr1/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getGSTR3BReport: async (outletId: string, from_date: string, to_date: string) => {
        const params = new URLSearchParams({
            outletId,
            from: from_date,
            to: to_date,
        });
        const response = await fetch(`${API_URL}/reports/gst/gstr3b/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    /** `summary: true` returns only the totals and the batch count (a few hundred bytes) instead of every product and batch (~580 KB). */
    getStockValuation: async (outletId: string, opts: { summary?: boolean } = {}) => {
        const response = await fetch(`${API_URL}/reports/inventory/valuation/?outletId=${outletId}${opts.summary ? '&summary=true' : ''}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getSalesSummary: async (outletId: string, filters?: any) => {
        let url = `${API_URL}/reports/sales/summary/?outletId=${outletId}`;
        if (filters?.from) url += `&from=${filters.from}`;
        if (filters?.to) url += `&to=${filters.to}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getGSTR2Report: async (outletId: string, filters: any) => {
        const params = new URLSearchParams({ outletId, from: filters.from, to: filters.to });
        const response = await fetch(`${API_URL}/reports/gst/gstr2/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getExpiryReport: async (outletId: string, filters?: any) => {
        let url = `${API_URL}/reports/expiry/?outletId=${outletId}`;
        if (filters?.days) url += `&days=${filters.days}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getInventoryMovement: async (outletId: string, filters: any) => {
        const params = new URLSearchParams({ outletId, from: filters.from, to: filters.to });
        if (filters?.productId) params.set('productId', filters.productId);
        const response = await fetch(`${API_URL}/reports/inventory/movement/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getStaffReport: async (outletId: string, filters: any) => {
        const params = new URLSearchParams({ outletId, from: filters.from, to: filters.to });
        const response = await fetch(`${API_URL}/reports/staff/performance/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getPurchaseReport: async (outletId: string, filters: any) => {
        // No dedicated endpoint yet — delegate to purchases list
        const params = new URLSearchParams({ outletId, startDate: filters.from, endDate: filters.to });
        const response = await fetch(`${API_URL}/purchases/?${params}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getBalanceSheet: async (outletId: string) => {
        const response = await fetch(`${API_URL}/reports/balance-sheet/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        return data.data;
    },
    reconcileGSTR2A: async (payload: { gstin: string; from: string; to: string }) => {
        const response = await fetch(`${API_URL}/reports/gstr2a/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const data = await response.json();
        return data.data;
    },
    getScheduleReport: async (outletId: string, filters: any) => {
        const params = new URLSearchParams({ outletId, schedule_type: filters.schedule_type, from: filters.from, to: filters.to });
        const response = await fetch(`${API_URL}/reports/schedule/?${params}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getTaxReport: async (outletId: string, filters: any): Promise<any> => {
        const searchParams = new URLSearchParams({ outletId });
        if (filters.from) searchParams.append('from', filters.from);
        if (filters.to) searchParams.append('to', filters.to);
        const response = await fetch(`${API_URL}/reports/tax/?${searchParams.toString()}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getBatchReport: async (outletId: string, filters: any): Promise<any> => {
        const searchParams = new URLSearchParams({ outletId });
        const formatDt = (d: any) => d instanceof Date ? d.toISOString().split('T')[0] : d;
        if (filters.from) searchParams.append('date_from', formatDt(filters.from));
        if (filters.to) searchParams.append('date_to', formatDt(filters.to));
        if (filters.report_type) searchParams.append('report_type', filters.report_type);
        if (filters.search) searchParams.append('search', filters.search);
        if (filters.expiry_within_days) searchParams.append('expiry_within_days', filters.expiry_within_days);
        const response = await fetch(`${API_URL}/reports/batch-wise/?${searchParams.toString()}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    exportErpReport: async (
        outletId: string,
        params: {
            reportType: string;
            format: string;
            lessReturns?: boolean;
            startDate: string;
            endDate: string;
        }
    ): Promise<Blob> => {
        let endpoint = '/reports/erp/sales-book/export/';
        if (params.reportType === 'gross-profit') {
            endpoint = '/reports/erp/gross-profit/export/';
        } else if (params.reportType === 'sales-return-book') {
            endpoint = '/reports/erp/sales-return-book/export/';
        } else if (params.reportType === 'gross-loss-return') {
            endpoint = '/reports/erp/gross-loss-return/export/';
        } else if (params.reportType === 'purchase-book' || params.reportType === 'consolidated-purchase-book') {
            endpoint = '/reports/erp/purchase-book/export/';
        } else if (params.reportType === 'purchase-return-book') {
            endpoint = '/reports/erp/purchase-return-book/export/';
        }

        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format,
        });
        if (params.lessReturns !== undefined) {
            searchParams.append('lessReturns', String(params.lessReturns));
        }
        if (params.reportType === 'consolidated-purchase-book') {
            searchParams.append('variant', 'consolidated');
        }

        const response = await fetch(`${API_URL}${endpoint}?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return await response.blob();
    },
    getErpSalesBook: async (
        outletId: string,
        params: {
            format?: string;
            lessReturns?: boolean;
            startDate: string;
            endDate: string;
        }
    ): Promise<any> => {
        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format || 'detailed',
            lessReturns: String(params.lessReturns ?? true),
        });
        const response = await fetch(`${API_URL}/reports/erp/sales-book/?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getErpGrossProfit: async (
        outletId: string,
        params: {
            format?: string;
            lessReturns?: boolean;
            startDate: string;
            endDate: string;
        }
    ): Promise<any> => {
        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format || 'detailed',
            lessReturns: String(params.lessReturns ?? true),
        });
        const response = await fetch(`${API_URL}/reports/erp/gross-profit/?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getErpSalesReturnBook: async (
        outletId: string,
        params: {
            format?: string;
            startDate: string;
            endDate: string;
        }
    ): Promise<any> => {
        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format || 'detailed',
        });
        const response = await fetch(`${API_URL}/reports/erp/sales-return-book/?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getErpGrossLossOnReturn: async (
        outletId: string,
        params: {
            format?: 'detailed' | 'summarised';
            startDate: string;
            endDate: string;
        }
    ): Promise<any> => {
        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format || 'detailed',
        });
        const response = await fetch(`${API_URL}/reports/erp/gross-loss-return/?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getErpPurchaseBook: async (
        outletId: string,
        params: {
            format?: string;
            lessReturns?: boolean;
            startDate: string;
            endDate: string;
        }
    ): Promise<any> => {
        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format || 'detailed',
            lessReturns: String(params.lessReturns ?? false),
        });
        const response = await fetch(`${API_URL}/reports/erp/purchase-book/?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    },
    getErpPurchaseReturnBook: async (
        outletId: string,
        params: {
            format?: string;
            startDate: string;
            endDate: string;
        }
    ): Promise<any> => {
        const searchParams = new URLSearchParams({
            outletId,
            startDate: params.startDate,
            endDate: params.endDate,
            format: params.format || 'detailed',
        });
        const response = await fetch(`${API_URL}/reports/erp/purchase-return-book/?${searchParams.toString()}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        return response.json();
    }
};

const realAccountsApi = {
    getDistributorOutstanding: async (outletId: string) => {
        const response = await fetch(`${API_URL}/outstanding/distributors/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        const raw: any[] = data.data ?? (Array.isArray(data) ? data : []);
        return raw.map((d: any) => ({
            distributorId:    d.distributorId,
            name:             d.distributorName ?? d.name ?? '',
            gstin:            d.gstin,
            phone:            d.phone,
            totalBills:       d.invoiceCount ?? d.totalBills ?? 0,
            paidBills:        d.paidBills ?? 0,
            overdueBills:     d.overdueBills ?? 0,
            totalOutstanding: d.totalOutstanding ?? 0,
            overdueAmount:    d.overdueAmount ?? 0,
            oldestDueDate:    d.oldestDueDate,
        }));
    },
    getCustomerOutstanding: async (outletId: string) => {
        const response = await fetch(`${API_URL}/outstanding/customers/?outletId=${outletId}`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        const raw: any[] = data.data ?? (Array.isArray(data) ? data : []);
        return raw.map((c: any) => ({
            customerId:       c.customerId,
            name:             c.customerName ?? c.name ?? '',
            phone:            c.phone,
            totalBills:       c.totalBills ?? 0,
            totalOutstanding: c.totalOutstanding ?? 0,
            overdueAmount:    c.overdueAmount ?? 0,
        }));
    },
    getUnpaidInvoices: async (distributorId: string, outletId?: string) => {
        let url = `${API_URL}/purchases/distributors/${distributorId}/outstanding/`;
        if (outletId) url += `?outletId=${outletId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    createPayment: async (payload: any) => {
        const response = await fetch(`${API_URL}/purchases/payments/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getPayments: async (outletId: string, filters?: any) => {
        let url = `${API_URL}/purchases/payments/?outletId=${outletId}`;
        if (filters?.distributorId) url += `&distributorId=${filters.distributorId}`;
        if (filters?.from) url += `&from=${filters.from}`;
        if (filters?.to) url += `&to=${filters.to}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    createReceipt: async (payload: any) => {
        const response = await fetch(`${API_URL}/receipts/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getReceipts: async (outletId: string, filters?: any) => {
        let url = `${API_URL}/receipts/?outletId=${outletId}`;
        if (filters?.customerId) url += `&customerId=${filters.customerId}`;
        if (filters?.from) url += `&from=${filters.from}`;
        if (filters?.to) url += `&to=${filters.to}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getExpenses: async (outletId: string, filters?: any) => {
        let url = `${API_URL}/expenses/?outletId=${outletId}`;
        if (filters?.from) url += `&from=${filters.from}`;
        if (filters?.to) url += `&to=${filters.to}`;
        if (filters?.head) url += `&head=${filters.head}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const json = await response.json();
        // Backend returns { success: true, data: [...], meta: {...} }; normalise to array
        return Array.isArray(json) ? json : (json?.data ?? []);
    },
    createExpense: async (payload: any) => {
        const response = await fetch(`${API_URL}/expenses/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getDistributorLedger: async (distributorId: string) => {
        return realDistributorsApi.getLedger(distributorId);
    },
    getCustomerLedger: async (customerId: string, outletId?: string, filters?: any) => {
        let url = `${API_URL}/customers/${customerId}/ledger/`;
        const params: string[] = [];
        if (outletId) params.push(`outletId=${outletId}`);
        if (filters?.from) params.push(`from=${filters.from}`);
        if (filters?.to) params.push(`to=${filters.to}`);
        if (params.length > 0) url += '?' + params.join('&');
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getCustomerUnpaidInvoices: async (customerId: string) => {
        const url = `${API_URL}/customers/${customerId}/outstanding/`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getTrialBalance: async (outletId: string, filters?: { from?: string; to?: string }) => {
        let url = `${API_URL}/trial-balance/?outlet_id=${outletId}`;
        if (filters?.from) url += `&from_date=${filters.from}`;
        if (filters?.to) url += `&to_date=${filters.to}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getGSTSummary: async (outletId: string, month?: string) => {
        let url = `${API_URL}/gst-summary/?outlet_id=${outletId}`;
        if (month) url += `&month=${month}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getBalanceSheet: async (outletId: string, params?: {
        as_on_date?: string;
        stock_valuation?: string;
        stock_scope?: string;
        show_opening?: boolean;
    }) => {
        let url = `${API_URL}/balance-sheet/?outlet_id=${outletId}`;
        if (params?.as_on_date) url += `&as_on_date=${params.as_on_date}`;
        if (params?.stock_valuation) url += `&stock_valuation=${params.stock_valuation}`;
        if (params?.stock_scope) url += `&stock_scope=${params.stock_scope}`;
        if (params?.show_opening) url += `&show_opening=true`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getProfitLoss: async (outletId: string, params?: {
        from_date?: string;
        to_date?: string;
        stock_valuation?: string;
        stock_scope?: string;
    }) => {
        let url = `${API_URL}/profit-loss/?outlet_id=${outletId}`;
        if (params?.from_date) url += `&from_date=${params.from_date}`;
        if (params?.to_date) url += `&to_date=${params.to_date}`;
        if (params?.stock_valuation) url += `&stock_valuation=${params.stock_valuation}`;
        if (params?.stock_scope) url += `&stock_scope=${params.stock_scope}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    
    // Dashboard endpoints
    getDashboardKPIs: async (outletId: string) => {
        const response = await fetch(`${API_URL}/dashboard/kpis/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getDashboardAging: async (outletId: string) => {
        const response = await fetch(`${API_URL}/dashboard/aging/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getDashboardUrgentActions: async (outletId: string) => {
        const response = await fetch(`${API_URL}/dashboard/urgent/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
};

const realChainApi = {
    listOrganizations: async () => {
        const response = await fetch(`${API_URL}/organizations/`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data;
    },
    getOrganization: async (id: string) => {
        const response = await fetch(`${API_URL}/organizations/${id}/`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data;
    },
    getChainDashboard: async (orgId: string, from?: string, to?: string) => {
        let url = `${API_URL}/organizations/dashboard/?orgId=${orgId}`;
        if (from) url += `&from=${from}`;
        if (to) url += `&to=${to}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data;
    },
    createOutlet: async (orgId: string, data: any) => {
        const response = await fetch(`${API_URL}/organizations/${orgId}/outlets/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(data),
        });
        await assertOk(response);
        const res = await response.json();
        return res.data;
    },
    getOrgOutlets: async (orgId: string) => {
        const response = await fetch(`${API_URL}/organizations/${orgId}/outlets/`, {
            headers: getHeaders(),
        });
        await assertOk(response);
        const data = await response.json();
        return data.data || data || [];
    },
    getAllOutlets: async (): Promise<{ id: string; name: string; city: string; state: string; phone: string }[]> => {
        // Super-admin shortcut: returns all outlets in their org without needing org_id
        const response = await fetch(`${API_URL}/organizations/outlets/all/`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
};


const realVoucherApi = {
    getLedgerGroups: async (outletId: string) => {
        const response = await fetch(`${API_URL}/ledger-groups/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    getLedgers: async (outletId: string, params?: { type?: string; voucherType?: string; search?: string; group?: string; filterGroup?: string; limit?: number }) => {
        let url = `${API_URL}/ledgers/?outletId=${outletId}`;
        if (params?.type) url += `&type=${params.type}`;
        if (params?.voucherType) url += `&voucherType=${params.voucherType}`;
        if (params?.filterGroup) url += `&filterGroup=${params.filterGroup}`;
        if (params?.search) url += `&search=${encodeURIComponent(params.search)}`;
        if (params?.group) url += `&group=${encodeURIComponent(params.group)}`;
        if (params?.limit) url += `&limit=${params.limit}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    getLedgerStatement: async (ledgerId: string, from?: string, to?: string, ordering?: string, page?: number, pageSize?: number, search?: string) => {
        let url = `${API_URL}/ledgers/${ledgerId}/statement/`;
        const params: string[] = [];
        if (from) params.push(`from=${from}`);
        if (to) params.push(`to=${to}`);
        if (ordering) params.push(`ordering=${encodeURIComponent(ordering)}`);
        if (page && page > 1) params.push(`page=${page}`);
        if (pageSize) params.push(`page_size=${pageSize}`);
        if (search && search.trim()) params.push(`search=${encodeURIComponent(search.trim())}`);
        if (params.length) url += '?' + params.join('&');
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    /**
     * The WHOLE statement, oldest first, for screens that list every entry (trial balance / balance sheet drill-downs).
     * A single call returns at most one page, so a busy ledger (Cash, with every cash sale) used to be cut off silently.
     */
    getLedgerStatementAll: async (ledgerId: string, from?: string, to?: string) => {
        const first = await realVoucherApi.getLedgerStatement(ledgerId, from, to, 'asc', 1, 2000);
        let transactions = [...(first.transactions || [])];
        let more = !!first.pagination?.has_more;
        for (let page = 2; more && page <= 30; page++) {                         // 30 x 2000 = 60,000 entries is the safety stop
            const next = await realVoucherApi.getLedgerStatement(ledgerId, from, to, 'asc', page, 2000);
            transactions = transactions.concat(next.transactions || []);
            more = !!next.pagination?.has_more;
        }
        return { ...first, transactions, pagination: first.pagination ? { ...first.pagination, page: 1, has_more: false } : first.pagination };
    },
    syncLedgers: async (outletId: string) => {
        const response = await fetch(`${API_URL}/ledgers/sync/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ outletId }),
        });
        await assertOk(response);
        return response.json();
    },
    getNextVoucherNo: async (outletId: string, type: string) => {
        const response = await fetch(`${API_URL}/ledgers/next-no/?outletId=${outletId}&type=${type}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getVouchers: async (outletId: string, type?: string) => {
        let url = `${API_URL}/vouchers/?outletId=${outletId}`;
        if (type) url += `&type=${type}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    getVoucherById: async (id: string): Promise<any> => {
        const response = await fetch(`${API_URL}/vouchers/${id}/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    createVoucher: async (payload: any) => {
        const response = await fetch(`${API_URL}/vouchers/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    updateVoucher: async (id: string, payload: any) => {
        const response = await fetch(`${API_URL}/vouchers/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getVoucherHistory: async (id: string) => {
        const response = await fetch(`${API_URL}/vouchers/${id}/history/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getDebitNotes: async (outletId: string) => {
        const response = await fetch(`${API_URL}/debit-notes/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    getDebitNote: async (id: string) => {
        const response = await fetch(`${API_URL}/debit-notes/${id}/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    createDebitNote: async (payload: any) => {
        const response = await fetch(`${API_URL}/debit-notes/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    updateDebitNote: async (id: string, payload: any) => {
        const response = await fetch(`${API_URL}/debit-notes/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    getCreditNotes: async (outletId: string) => {
        const response = await fetch(`${API_URL}/credit-notes/?outletId=${outletId}`, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    createCreditNote: async (payload: any) => {
        const response = await fetch(`${API_URL}/credit-notes/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    createLedger: async (payload: any) => {
        const response = await fetch(`${API_URL}/ledgers/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    updateLedger: async (ledgerId: string, payload: any) => {
        const response = await fetch(`${API_URL}/ledgers/${ledgerId}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    createLedgerGroup: async (payload: { outletId: string; name: string; nature: string; parentId?: string }) => {
        const response = await fetch(`${API_URL}/ledger-groups/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    searchPurchaseInvoices: async (outletId: string, q: string) => {
        const response = await fetch(
            `${API_URL}/purchases/invoices/search/?outletId=${encodeURIComponent(outletId)}&q=${encodeURIComponent(q)}`,
            { headers: getHeaders() }
        );
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    searchSaleInvoices: async (outletId: string, q: string, customerId?: string, signal?: AbortSignal) => {
        let url = `${API_URL}/sales/invoices/search/?outletId=${encodeURIComponent(outletId)}&q=${encodeURIComponent(q)}`;
        if (customerId) url += `&customerId=${encodeURIComponent(customerId)}`;
        const response = await fetch(url, { headers: getHeaders(), signal });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    getLedgerOutstanding: async (ledgerId: string) => {
        const response = await fetch(`${API_URL}/ledgers/${ledgerId}/outstanding/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getPendingBills: async (outletId: string, ledgerId: string, excludeVoucherId?: string) => {
        let url = `${API_URL}/ledgers/${ledgerId}/pending-bills/?outletId=${outletId}`;
        if (excludeVoucherId) url += `&exclude_voucher_id=${excludeVoucherId}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return data.data || [];
    },
    createSalesReturn: async (payload: any) => {
        const response = await fetch(`${API_URL}/sales/return/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
    updateSalesReturn: async (id: string, payload: any) => {
        const response = await fetch(`${API_URL}/sales/returns/${id}/`, {
            method: 'PUT',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        return response.json();
    },
};

const realDoctorsApi = {
    search: async (outletId: string, search?: string, limit?: number): Promise<any[]> => {
        let url = `${API_URL}/doctors/?outletId=${outletId}`;
        if (search) url += `&search=${encodeURIComponent(search)}`;
        if (limit) url += `&limit=${limit}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        const data = await response.json();
        return (data.data || []).map((d: any) => ({
            id: d.id,
            name: d.name,
            regNo: d.registrationNo ?? d.regNo ?? '',
            degree: d.degree ?? '',
            qualification: d.qualification ?? '',
            specialty: d.specialty ?? d.specialization ?? '',
            hospitalName: d.hospitalName ?? '',
            address: d.address ?? '',
            phone: d.phone ?? '',
            outletId,
            isActive: true,
        }));
    },
    create: async (payload: { 
        name: string; 
        registrationNo: string; 
        outletId: string; 
        qualification?: string; 
        phone?: string;
        degree?: string;
        hospitalName?: string;
        address?: string;
        specialty?: string;
    }): Promise<any> => {
        const response = await fetch(`${API_URL}/doctors/`, {
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify(payload),
        });
        await assertOk(response);
        const data = await response.json();
        const d = data.data;
        return {
            id: d.id,
            name: d.name,
            regNo: d.registrationNo ?? d.regNo ?? '',
            specialty: d.specialization ?? '',
            phone: d.phone ?? '',
            outletId: payload.outletId,
            isActive: true,
        };
    },
};


const realGstApi = {
    getPeriods: async () => {
        const response = await fetch(`${API_URL}/gst/periods/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getSummary: async (start: string, end: string, returnType?: string) => {
        const params: Record<string, string> = { start, end, start_date: start, end_date: end };
        if (returnType) params.return_type = returnType;
        const query = new URLSearchParams(params).toString();
        const response = await fetch(`${API_URL}/gst/summary/?${query}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getReconciliation: async (fp: string) => {
        const response = await fetch(`${API_URL}/gst/reconciliation/${fp}/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    validateGSTR1: async (mmyyyy: string) => {
        const response = await fetch(`${API_URL}/gst/validate/${mmyyyy}/gstr1/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getGSTR1Invoices: async (start: string, end: string, filters: { report_type?: string, tax_filter?: string } = {}) => {
        const query = new URLSearchParams({ start, end, start_date: start, end_date: end, ...filters } as Record<string, string>).toString();
        const response = await fetch(`${API_URL}/gst/gstr1-invoices/?${query}`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getGSTR2BReconciliationData: async (fp: string) => {
        const response = await fetch(`${API_URL}/gst/periods/${fp}/gstr2b-reconciliation/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    generateExport: async (fp: string, exportType: string) => {
        const response = await fetch(`${API_URL}/gst/export/${fp}/${exportType}/`, { headers: getHeaders() });
        await assertOk(response);
        const blob = await response.blob();
        
        let filename = `GST_Export_${exportType}_${fp}`;
        const disposition = response.headers.get('content-disposition');
        if (disposition && disposition.indexOf('filename=') !== -1) {
            const filenameRegex = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/;
            const matches = filenameRegex.exec(disposition);
            if (matches != null && matches[1]) { 
                filename = matches[1].replace(/['"]/g, '');
            }
        } else {
            if (exportType.includes('excel')) {
                filename += exportType.includes('gstr3b') ? '.xlsm' : '.xlsx';
            } else if (exportType.includes('pdf')) {
                filename += '.pdf';
            } else {
                filename += '.json';
            }
        }
        
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    generateReconciliationExport: async (period: string) => {
        const response = await fetch(`${API_URL}/gst/periods/${period}/export/reconciliation/`, { headers: getHeaders() });
        await assertOk(response);
        const blob = await response.blob();
        
        let filename = `MediFlow_Reconciliation_Audit_${period}.xlsx`;
        const disposition = response.headers.get('content-disposition');
        if (disposition && disposition.indexOf('filename=') !== -1) {
            const filenameRegex = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/;
            const matches = filenameRegex.exec(disposition);
            if (matches != null && matches[1]) { 
                filename = matches[1].replace(/['"]/g, '');
            }
        }
        
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    getAuditHistory: async (page: number = 1, period?: string, exportType?: string) => {
        let url = `${API_URL}/gst/audit/?page=${page}`;
        if (period) url += `&period=${period}`;
        if (exportType) url += `&export_type=${exportType}`;
        const response = await fetch(url, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    getSandboxStatus: async () => {
        const response = await fetch(`${API_URL}/gst/sandbox/status/`, { headers: getHeaders() });
        await assertOk(response);
        return response.json();
    },
    requestSandboxOTP: async () => {
        const response = await fetch(`${API_URL}/gst/sandbox/request-otp/`, { 
            method: 'POST',
            headers: getHeaders() 
        });
        await assertOk(response);
        return response.json();
    },
    verifySandboxOTP: async (otp: string) => {
        const response = await fetch(`${API_URL}/gst/sandbox/verify-otp/`, { 
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ otp })
        });
        await assertOk(response);
        return response.json();
    },
    syncSandboxGstr2b: async (period: string) => {
        const response = await fetch(`${API_URL}/gst/sandbox/gstr2b/sync/`, { 
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ period })
        });
        await assertOk(response);
        return response.json();
    },
    getSandboxGstr2bStatus: async (period: string) => {
        const response = await fetch(`${API_URL}/gst/sandbox/gstr2b/status/?period=${period}`, { 
            method: 'GET',
            headers: getHeaders()
        });
        await assertOk(response);
        return response.json();
    },
    runSandboxGstr2bReconciliation: async (period: string) => {
        const response = await fetch(`${API_URL}/gst/sandbox/reconciliation/run/`, { 
            method: 'POST',
            headers: getHeaders(),
            body: JSON.stringify({ period })
        });
        await assertOk(response);
        return response.json();
    },
    getGstr2aWarning: async (period: string) => {
        const response = await fetch(`${API_URL}/gst/periods/${period}/gstr2a-warning/`, { 
            method: 'GET',
            headers: getHeaders()
        });
        await assertOk(response);
        return response.json();
    }
};

export const authApi = realAuthApi;
export const productsApi = realProductsApi;
export const salesApi = realSalesApi;
export const creditApi = realCreditApi;
export const dashboardApi = realDashboardApi;
export const staffApi = realStaffApi;
export const inventoryApi = realInventoryApi;
export const purchasesApi = realPurchasesApi;
export const distributorsApi = realDistributorsApi;
export const customersApi = realCustomersApi;
export const attendanceApi = realAttendanceApi;
export const reportsApi = realReportsApi;
export const accountsApi = realAccountsApi;
export const settingsApi = realSettingsApi;
export const chainApi = realChainApi;
export const voucherApi = realVoucherApi;
export const doctorsApi = realDoctorsApi;
export const gstApi = realGstApi;
export const exportErpReport = realReportsApi.exportErpReport;
export const getErpSalesBook = realReportsApi.getErpSalesBook;
export const getErpGrossProfit = realReportsApi.getErpGrossProfit;
export const getErpSalesReturnBook = realReportsApi.getErpSalesReturnBook;
export const getErpGrossLossOnReturn = realReportsApi.getErpGrossLossOnReturn;
export const getErpPurchaseBook = realReportsApi.getErpPurchaseBook;
export const getErpPurchaseReturnBook = realReportsApi.getErpPurchaseReturnBook;
