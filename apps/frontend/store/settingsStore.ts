import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type {
    OutletSettings, GSTSettings, PrinterSettings, BillingSettings,
    AttendanceSettings, NotificationSettings, AppPreferences,
} from '../types';
import { STATE_CODES } from '@mediflow/constants';

// ── Per-outlet storage key ─────────────────────────────────────────────────
// Each outlet gets its own localStorage bucket so settings never bleed across.
function getStorageKey(outletId?: string | null): string {
    return outletId ? `mediflow-settings-${outletId}` : 'mediflow-settings-default';
}

const DEFAULT_OUTLET: OutletSettings = {
    outletName: '',
    outletAddress: '',
    outletCity: '',
    outletState: 'Maharashtra',
    outletPincode: '',
    outletPhone: '',
    outletEmail: '',
    outletGstin: '',
    outletDrugLicenseNo: '',
    outletLogoUrl: null,
    invoiceFooter: 'Thank you for your purchase!',
    invoiceHeader: '',
};

const DEFAULT_GST: GSTSettings = {
    gstType: 'intrastate',
    enableGST: true,
    defaultGSTRate: 12,
    roundOffInvoice: true,
    showGSTBreakup: true,
    outletStateCode: '27',
    enableEwayBill: false,
    enableEinvoice: false,
};

const DEFAULT_PRINTER: PrinterSettings = {
    printerType: 'a4',
    invoicePaper: 'a4',
    thermalWidth: '80mm',
    autoPrintAfterBill: false,
    printCopies: 1,
};

const DEFAULT_BILLING: BillingSettings = {
    defaultDiscountPct: 0,
    allowNegativeStock: false,
    requirePinForEveryBill: true,
    pinSessionTimeoutMins: 30,
    enableLooseTablets: true,
    defaultQuantityMode: 'loose' as const,
    enableCreditSales: true,
    creditWarningThresholdPct: 80,
    enableWhatsAppReceipt: true,
};

const DEFAULT_ATTENDANCE: AttendanceSettings = {
    attendanceGraceMinutes: 10,
    kioskPhotoCapture: true,
    kioskAutoResetSeconds: 5,
    enableAttendance: true,
    workingHoursPerDay: 8,
    allowedAttendanceIps: '',
    attendanceLatitude: '',
    attendanceLongitude: '',
    attendanceRadiusMeters: 100,
};

const DEFAULT_NOTIFICATIONS: NotificationSettings = {
    notifyLowStock: true,
    lowStockThreshold: 10,
    notifyExpiryDays: 90,
    notifyOverdueCredit: true,
    notifyRefillDue: true,
    whatsappNotifications: false,
};

const DEFAULT_PREFERENCES: AppPreferences = {
    theme: 'light',
    language: 'en',
    dateFormat: 'dd/MM/yyyy',
    compactMode: false,
    sidebarCollapsed: false,
};

interface SettingsState extends
    OutletSettings,
    GSTSettings,
    PrinterSettings,
    BillingSettings,
    AttendanceSettings,
    NotificationSettings,
    AppPreferences {
    // Legacy fields kept for backward compatibility
    selectedOutletId: string | null;
    isSidebarCollapsed: boolean;

    // Legacy actions (preserved for backward compat)
    setOutletId: (id: string) => void;
    toggleSidebar: () => void;
    setSidebarCollapsed: (v: boolean) => void;
    setPrinterType: (t: 'a4' | 'thermal' | 'thermal_80mm') => void;
    setInvoicePaper: (paper: PrinterSettings['invoicePaper']) => void;
    setKioskPhotoCapture: (v: boolean) => void;
    setKioskAutoResetSeconds: (v: number) => void;
    setAttendanceGraceMinutes: (v: number) => void;

    // Grouped update actions
    updateOutletSettings: (data: Partial<OutletSettings>) => void;
    updateGSTSettings: (data: Partial<GSTSettings>) => void;
    updatePrinterSettings: (data: Partial<PrinterSettings>) => void;
    updateBillingSettings: (data: Partial<BillingSettings>) => void;
    updateAttendanceSettings: (data: Partial<AttendanceSettings>) => void;
    updateNotificationSettings: (data: Partial<NotificationSettings>) => void;
    updatePreferences: (data: Partial<AppPreferences>) => void;
    resetToDefaults: () => void;
    
    _hasHydrated: boolean;
    setHasHydrated: (state: boolean) => void;
}

export const useSettingsStore = create<SettingsState>()(
    persist(
        (set) => ({
            // Legacy
            selectedOutletId: null,
            isSidebarCollapsed: false,
            _hasHydrated: false,

            // Outlet
            ...DEFAULT_OUTLET,

            // GST
            ...DEFAULT_GST,

            // Printer
            ...DEFAULT_PRINTER,

            // Billing
            ...DEFAULT_BILLING,

            // Attendance
            ...DEFAULT_ATTENDANCE,

            // Notifications
            ...DEFAULT_NOTIFICATIONS,

            // Preferences
            ...DEFAULT_PREFERENCES,

            // ── Legacy actions ────────────────────────────────────────
            setOutletId: (id) => set({ selectedOutletId: id }),
            toggleSidebar: () =>
                set((s) => ({
                    isSidebarCollapsed: !s.isSidebarCollapsed,
                    sidebarCollapsed: !s.isSidebarCollapsed,
                })),
            setSidebarCollapsed: (v) =>
                set({ isSidebarCollapsed: v, sidebarCollapsed: v }),
            setPrinterType: (t) => set({ printerType: t }),
            setInvoicePaper: (paper) => set({ invoicePaper: paper }),
            setKioskPhotoCapture: (v) => set({ kioskPhotoCapture: v }),
            setKioskAutoResetSeconds: (v) => set({ kioskAutoResetSeconds: v }),
            setAttendanceGraceMinutes: (v) => set({ attendanceGraceMinutes: v }),
            setHasHydrated: (v) => set({ _hasHydrated: v }),

            // ── Grouped actions ───────────────────────────────────────
            updateOutletSettings: (data) => {
                // M9: whenever outletState changes, re-derive outletStateCode
                // so the two values never drift out of sync.
                const extra: Partial<SettingsState> = {};
                if (data.outletState !== undefined) {
                    extra.outletStateCode = STATE_CODES[data.outletState] ?? '';
                }
                set({ ...data, ...extra });
            },
            updateGSTSettings: (data) => set(data),
            updatePrinterSettings: (data) => set(data),
            updateBillingSettings: (data) => set(data),
            updateAttendanceSettings: (data) => set(data),
            updateNotificationSettings: (data) => set(data),
            updatePreferences: (data) => {
                // Sync sidebarCollapsed → isSidebarCollapsed
                const extra: Partial<SettingsState> = {};
                if (data.sidebarCollapsed !== undefined) {
                    extra.isSidebarCollapsed = data.sidebarCollapsed;
                }
                set({ ...data, ...extra });
            },
            resetToDefaults: () =>
                set({
                    ...DEFAULT_OUTLET,
                    ...DEFAULT_GST,
                    ...DEFAULT_PRINTER,
                    ...DEFAULT_BILLING,
                    ...DEFAULT_ATTENDANCE,
                    ...DEFAULT_NOTIFICATIONS,
                    ...DEFAULT_PREFERENCES,
                    isSidebarCollapsed: false,
                }),
        }),
        {
            name: getStorageKey(
                typeof window !== 'undefined'
                    ? (() => {
                        // Try to read the current outlet ID from the persisted auth store
                        try {
                            const auth = JSON.parse(localStorage.getItem('mediflow-auth') || '{}');
                            return auth?.state?.user?.outletId ?? null;
                        } catch { return null; }
                    })()
                    : null
            ),
            skipHydration: true,
            // `selectedOutletId` is the *active outlet of this tab*, not a per-outlet setting. It used
            // to be saved inside the per-outlet bucket, so switching A -> B wrote "B" into A's bucket
            // and coming back to A loaded "B" again: the header, billing and every `?outletId=` call
            // then pointed at the wrong outlet. It now lives in memory only and is set from the
            // server's answer (login, switch-outlet, /auth/me): see lib/outletContext.ts.
            partialize: ({ selectedOutletId: _active, ...persisted }) => persisted,
            // Buckets written by older builds still contain `selectedOutletId`: never load it.
            merge: (persisted, current) => ({
                ...current,
                ...(persisted as Partial<SettingsState>),
                selectedOutletId: current.selectedOutletId,
            }),
            version: 3,
            migrate: (state: any, v: number) => {
                if (v < 2) {
                    if (state.printerType === 'thermal_80mm') {
                        state.printerType = 'thermal'
                        state.thermalWidth = '80mm'
                    }
                    // 57mm thermal disabled — fall back to A4
                    // if (state.printerType === 'thermal_57mm') {
                    //     state.printerType = 'thermal'
                    //     state.thermalWidth = '58mm'
                    // }
                    if (state.printerType === 'thermal_57mm') {
                        state.printerType = 'a4'
                    }
                }
                if (v < 3) {
                    // M9: re-derive outletStateCode from outletState to fix
                    // any persisted data where the two values drifted apart.
                    if (state.outletState) {
                        state.outletStateCode = STATE_CODES[state.outletState] ?? state.outletStateCode ?? '27'
                    }
                }
                return state
            },
        }
    )
);

// ── Helper: point the store at the new outlet's localStorage bucket after a switch ──────
// Settings are saved per outlet. Zustand's `rehydrate()` only overwrites what the bucket holds, and
// when the bucket does not exist yet (first visit to that outlet) it keeps the CURRENT in-memory
// values and then saves them into the new bucket: outlet A's name, address, GSTIN and printer
// setup ended up as outlet B's. So an outlet with nothing saved starts from the defaults instead.
export function rehydrateSettingsForOutlet(outletId: string) {
    const name = getStorageKey(outletId);
    useSettingsStore.persist.setOptions({ name });
    let hasSavedSettings = false;
    try {
        hasSavedSettings = typeof window !== 'undefined' && window.localStorage.getItem(name) !== null;
    } catch { /* storage blocked: behave like a first visit */ }
    if (hasSavedSettings) {
        useSettingsStore.persist.rehydrate();
    } else {
        useSettingsStore.getState().resetToDefaults();
    }
    useSettingsStore.getState().setHasHydrated(true);
}
