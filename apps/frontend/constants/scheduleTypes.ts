export const SCHEDULE_TYPE_OPTIONS = [
  { value: 'OTC',        label: 'OTC / General' },
  { value: 'G',          label: 'Schedule G' },
  { value: 'H',          label: 'Schedule H' },
  { value: 'H1',         label: 'Schedule H1' },
  { value: 'X',          label: 'Schedule X' },
  { value: 'C',          label: 'Schedule C (Biological)' },
  { value: 'Narcotic',   label: 'Narcotic (NDPS)' },
  { value: 'Ayurvedic',  label: 'Ayurvedic / Herbal' },
  { value: 'Surgical',   label: 'Surgical / Device' },
  { value: 'Cosmetic',   label: 'Cosmetic' },
  { value: 'Veterinary', label: 'Veterinary' },
] as const;

/** Schedules that require doctor/patient details on sale */
export const PRESCRIPTION_REQUIRED_SCHEDULES = ['G', 'H', 'H1', 'X', 'C', 'Narcotic'] as const;

const RX_SET = new Set(PRESCRIPTION_REQUIRED_SCHEDULES.map((s) => s.toUpperCase()));

/** True if the product's schedule requires a prescription / medical supervision. */
export function isPrescriptionSchedule(type?: string | null): boolean {
  const clean = (type || '').trim().toUpperCase();
  return clean.length > 0 && RX_SET.has(clean);
}

/** Schedules with the strictest controls (mandatory, not just recommended) */
export const STRICT_CONTROLLED_SCHEDULES = ['H1', 'X', 'C', 'Narcotic'] as const;

/**
 * Printed prescription markers per Drugs & Cosmetics Act (India).
 * Used on invoice line items and cart badges.
 * OTC / unrecognised schedules → '' (no marker).
 */
export const SCHEDULE_MARKERS: Record<string, string> = {
  H:        'Rx',
  H1:       'Rx\u2726', // visually distinct from plain H (✦)
  X:        'NRx',
  Narcotic: 'NRx',
  G:        'G',
  C:        'C',
};

/** Consistent color classes (background, text, border) for schedule-type badges; all prescription-required schedules use red text. */
export const SCHEDULE_BADGE_COLORS: Record<string, string> = {
  H1:         'bg-red-100 text-red-700 border-red-300',
  H:          'bg-orange-50 text-red-600 border-red-200',
  X:          'bg-purple-50 text-red-700 border-red-200',
  C:          'bg-blue-50 text-red-600 border-red-200',
  G:          'bg-yellow-50 text-red-600 border-red-200',
  Narcotic:   'bg-rose-100 text-red-700 border-red-300',
  Ayurvedic:  'bg-green-100 text-green-700 border-green-200',
  Surgical:   'bg-sky-100 text-sky-700 border-sky-200',
  Cosmetic:   'bg-pink-100 text-pink-700 border-pink-200',
  Veterinary: 'bg-teal-100 text-teal-700 border-teal-200',
  OTC:        'bg-slate-100 text-slate-500 border-slate-200',
};
