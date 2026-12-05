import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { createDebouncedJSONStorage } from '../lib/debouncedStorage';
import { v4 as uuidv4 } from 'uuid';
import { calculateRowTotals } from '../lib/cartUtils';
import { isControlledSchedule } from '../lib/scheduleRules';
import { distributeSmartDiscounts, floorsOf, lineNetAmount, toPaise } from '../lib/billingMarginUtils';
import { billCustomerFromLedger, ledgerAfterCustomerEdit, ledgerHasCustomer, patientAfterCustomerEdit, type SavedCustomer } from '../lib/billCustomer';
import {
    CartItem,
    StaffPinVerifyResponse,
    Customer,
    Doctor,
    Ledger,
    FamilyMember,
    PaymentSplit,
    ScheduleHData,
    BillTotals,
    SaleInvoice,
    DraftBill,
    DraftStatus
} from '../types';
import { billDiscountPctOf } from '../lib/billDiscount';

interface BillingState {
    drafts: Record<string, DraftBill>;
    activeDraftId: string | null;

    activeStaff: StaffPinVerifyResponse | null;
    isPinVerified: boolean;

    // Transient UI State (Not preserved in draft)
    isCartOpen: boolean;
    isCustomerSelectorOpen: boolean;
    searchQuery: string;
    lastInvoice: SaleInvoice | null;
    editingSaleId: string | null;
    editingReturnInfo: { count: number; total: number; summary: { returnNo: string; returnDate: string; totalAmount: number; reason: string }[] } | null;
    revisionAction: string | null;
    revisionReasonCode: string | null;
    revisionReasonText: string | null;

    backendRateErrors: Record<string, string>;
    
    // UI Feature Flags
    showMarginInfo: boolean;
    landingCostIncludeGst: boolean;
    setLandingCostIncludeGst: (val: boolean) => void;
    
    // Actions - Draft Management
    createDraft: () => string;
    switchDraft: (id: string) => void;
    replaceDraftId: (oldId: string, newId: string) => void;
    closeDraft: (id: string) => void;
    updateDraftHeader: (id: string, updates: Partial<Omit<DraftBill, 'id' | 'cart'>>) => void;
    setDraftDocumentMode: (id: string, mode: 'invoice' | 'quotation') => void;
    setSaleType: (id: string, type: 'RETAIL' | 'WHOLESALE') => void;
    setDraftValidUntil: (id: string, dateStr: string | undefined) => void;
    setDraftSaveStatus: (id: string, status: 'saving' | 'saved' | 'error' | 'offline', time?: string) => void;

    // Actions - Active Draft Setters (Helpers)
    setCustomer: (c: Customer | null) => void;
    setCustomerLedger: (l: Ledger | null) => void;
    /**
     * The server refused a bill because the discount took lines below cost, and sent those lines' real floors.
     * Put them on the matching cart lines (every open bill): the totals then re-spread the discount correctly by themselves.
     */
    applyCostFloors: (floors: Array<{ batchId: string; retailCostFloor?: number; wholesaleCostFloor?: number }>) => void;
    /** A customer was edited: every open bill that carries them shows the saved details (the person billed for is kept). */
    applyCustomerEdit: (saved: SavedCustomer) => void;
    setDoctor: (d: Doctor | null) => void;
    setHospitalName: (name: string | null) => void;
    setPayment: (payment: Partial<PaymentSplit>) => void;
    setScheduleHData: (data: ScheduleHData | null) => void;
    /** The bill discount typed as a percent (replaces a rupee one). */
    setExtraDiscountPct: (pct: number) => void;
    /** The bill discount typed in rupees (replaces a percent one): stays that many rupees however the bill changes. */
    setExtraDiscountRupees: (rupees: number) => void;

    // Actions - Cart Management (Scoped to Active Draft)
    addToCart: (draftId: string | null | undefined, item: CartItem) => void;
    removeFromCart: (draftId: string | null | undefined, batchId: string) => void;
    updateCartItem: (draftId: string | null | undefined, batchId: string, updates: Partial<CartItem>) => void;
    applyDiscountToItem: (draftId: string | null | undefined, batchId: string, pct: number) => void;
    clearCart: (draftId?: string | null | any) => void;

    // Computed
    getDraftTotals: (id: string) => BillTotals;
    hasScheduleHItems: (id: string) => boolean;
    cartCount: (id?: string | null) => number;

    // Global UI Actions
    setActiveStaff: (staff: StaffPinVerifyResponse) => void;
    clearPin: () => void;
    setIsPinVerified: (verified: boolean) => void;
    setSearchQuery: (q: string) => void;
    toggleCart: () => void;
    setCustomerSelectorOpen: (open: boolean) => void;
    setLastInvoice: (inv: SaleInvoice | null) => void;
    setEditingSaleId: (id: string | null, updatedAt?: string | null) => void;
    setPatient: (patient: FamilyMember | null) => void;
    /** Non-valued customer: keep only a name on the bill (clears any customer). */
    setWalkInName: (name: string | null) => void;
    /** Counter bill: a generic cash sale with no customer, patient or name. */
    startCounterBill: () => void;
    setEditingReturnInfo: (info: BillingState['editingReturnInfo']) => void;
    setRevisionContext: (action: string | null, reasonCode: string | null, reasonText: string | null) => void;
    resetBilling: () => void;
    setDrafts: (drafts: Record<string, DraftBill>, activeId: string | null) => void;

    setBackendRateError: (batchId: string, errorMsg: string) => void;
    clearBackendRateError: (batchId: string) => void;
    clearAllBackendRateErrors: () => void;
    
    toggleMarginInfo: () => void;

    // Session bill counter
    billsToday: number;
    incrementBillsToday: () => void;

    // Hydration lifecycle
    _hasHydrated: boolean;
    setHasHydrated: (state: boolean) => void;
}

const initialPayment: PaymentSplit = {
    method: 'cash',
    amount: 0,
    cashTendered: 0,
    cashReturned: 0
};

/** The line's stored money fields, always re-derived from its price and quantity (one rule: lineNetAmount). */
const withLineAmounts = (item: CartItem, saleType: 'RETAIL' | 'WHOLESALE' = 'RETAIL'): CartItem => {
    const totalAmount = lineNetAmount(item, saleType);
    const taxableAmount = totalAmount / (1 + Number(item.gstPct ?? item.gstRate ?? 0) / 100);
    return { ...item, totalAmount, taxableAmount, gstAmount: totalAmount - taxableAmount };
};

const createEmptyDraft = (id: string, localSessionId?: string): DraftBill => ({
    id,
    localSessionId: localSessionId || uuidv4(),
    documentMode: 'invoice',
    saleType: 'RETAIL',
    billingBasis: 'MRP',
    transporterId: '',
    vehicleNo: '',
    transDistance: '',
    transMode: 1,
    vehicleType: 'R',
    placeOfSupply: '',
    isInterstate: false,
    customer: null,
    customerLedger: null,
    doctor: null,
    hospitalName: null,
    prescriptionNo: null,
    scheduleHData: null,
    prescriptionImageUrl: null,
    cart: [],
    payment: { ...initialPayment },
    extraDiscountPct: 0,
    status: 'draft',
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
});

export const useBillingStore = create<BillingState>()(
    persist(
        (set, get) => ({
            drafts: {},
            activeDraftId: null,

            activeStaff: null,
            isPinVerified: false,
            _hasHydrated: false,
            setHasHydrated: (state) => set({ _hasHydrated: state }),

    isCartOpen: false,
    isCustomerSelectorOpen: false,
    searchQuery: '',
    lastInvoice: null,
    editingSaleId: null,
    editingReturnInfo: null,
    revisionAction: null,
    revisionReasonCode: null,
    revisionReasonText: null,
    billsToday: 0,
    backendRateErrors: {},
    
    showMarginInfo: true,
    landingCostIncludeGst: false,
    setLandingCostIncludeGst: (val) => set({ landingCostIncludeGst: val }),

    // --- Draft Management ---

    createDraft: () => {
        const state = get();
        if (Object.keys(state.drafts).length >= 10) {
            // Prevent creating too many drafts
            return '';
        }
        
        const id = `local-${uuidv4()}`;
        const newDraft = createEmptyDraft(id);
        set((state) => ({
            drafts: { ...state.drafts, [id]: newDraft },
            activeDraftId: id,
        }));
        return id;
    },

    switchDraft: (id) => set((state) => {
        if (state.drafts[id]) {
            return { activeDraftId: id };
        }
        return state;
    }),

    replaceDraftId: (oldId, newId) => set((state) => {
        const drafts = { ...state.drafts };
        if (!drafts[oldId]) return state;
        
        const draft = { ...drafts[oldId] };
        draft.id = newId;
        if (!draft.localSessionId) {
            draft.localSessionId = oldId;
        }
        drafts[newId] = draft;
        delete drafts[oldId];
        
        return {
            drafts,
            activeDraftId: state.activeDraftId === oldId ? newId : state.activeDraftId
        };
    }),

    closeDraft: (id) => {
        if (typeof window !== 'undefined' && id && !id.startsWith('local-')) {
            import('@/lib/apiClient').then(({ API_URL, getHeaders }) => {
                if (!API_URL || !getHeaders) return;
                fetch(`${API_URL}/sales/drafts/${id}/`, { method: 'DELETE', headers: getHeaders() }).catch(() => {});
            }).catch(() => {});
        }
        set((state) => {
            const newDrafts = { ...state.drafts };
            delete newDrafts[id];
            
            const remainingKeys = Object.keys(newDrafts);
            let newActiveId = state.activeDraftId;
            
            if (state.activeDraftId === id) {
                newActiveId = remainingKeys.length > 0 ? remainingKeys[0] : null;
            }
            
            return { drafts: newDrafts, activeDraftId: newActiveId };
        });
    },

    updateDraftHeader: (id, updates) => set((state) => {
        const draft = state.drafts[id];
        if (!draft) return state;
        // whoever sets a percent (a loaded quotation, a repeated order) replaces a rupee discount typed before
        const discount = 'extraDiscountPct' in updates && !('extraDiscountRupees' in updates) ? { extraDiscountRupees: undefined } : {};
        return {
            drafts: {
                ...state.drafts,
                [id]: { ...draft, ...updates, ...discount, updatedAt: new Date().toISOString() }
            }
        };
    }),

    setDraftSaveStatus: (id, status, time) => set((state) => {
        const draft = state.drafts[id];
        if (!draft) return state;
        return {
            drafts: {
                ...state.drafts,
                [id]: { 
                    ...draft, 
                    saveStatus: status,
                    ...(time ? { lastSavedAt: time } : {})
                }
            }
        };
    }),

    setSaleType: (id, type) => set((state) => {
        const draft = state.drafts[id];
        if (!draft) return state;

        const updatedCart = (draft.cart || []).map((item) => {
            // 1. Swap the base rate
            let newRate = item.rate;
            if (type === 'WHOLESALE') {
                newRate = 0;
            } else {
                newRate = item.mrp || 0;
            }

            // 2. Recalculate row math with the new rate
            const updatedItem: CartItem = { ...item, rate: newRate, saleRate: newRate };
            const rowMath = calculateRowTotals(updatedItem, draft.extraDiscountPct || 0, type);

            return {
                ...updatedItem,
                ...rowMath,
                totalAmount: rowMath.totalAmount ?? rowMath.sellAmount,
                rate: rowMath.rate ?? newRate,
            };
        });

        return {
            drafts: {
                ...state.drafts,
                [id]: {
                    ...draft,
                    saleType: type,
                    // Wholesale sells to ONE party (a person or a business): there is no "billing for" a family member
                    patient: type === 'WHOLESALE' ? null : draft.patient,
                    billingBasis: type === 'WHOLESALE' ? 'PTR' : (draft.billingBasis === 'PTR' ? 'MRP' : draft.billingBasis),
                    cart: updatedCart,
                    updatedAt: new Date().toISOString()
                }
            }
        };
    }),

    setDraftDocumentMode: (id, mode) => set((state) => {
        const draft = state.drafts[id];
        if (!draft) return state;
        
        let validUntil = draft.validUntil;
        if (mode === 'quotation' && !validUntil) {
            const d = new Date();
            d.setDate(d.getDate() + 7);
            validUntil = d.toISOString().split('T')[0];
        }
        
        return {
            drafts: {
                ...state.drafts,
                [id]: { ...draft, documentMode: mode, validUntil }
            }
        };
    }),

    setDraftValidUntil: (id, dateStr) => set((state) => {
        const draft = state.drafts[id];
        if (!draft) return state;
        return {
            drafts: {
                ...state.drafts,
                [id]: { ...draft, validUntil: dateStr }
            }
        };
    }),

    // --- Active Draft Setters (Helpers for current UI) ---
    
    setCustomer: (customer) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { customer });
    },
    
    setCustomerLedger: (customerLedger) => {
        const activeId = get().activeDraftId;
        // Changing the customer also drops the patient: they belonged to the previous customer's account.
        if (activeId) get().updateDraftHeader(activeId, { customerLedger, patient: null, ...(customerLedger ? { walkInName: null } : {}) });
    },

    applyCostFloors: (floors) => set((state) => {
        const byBatch = new Map((floors || []).filter((f) => f && f.batchId).map((f) => [f.batchId, f]));
        if (byBatch.size === 0) return state;
        const drafts = { ...state.drafts };
        for (const [id, draft] of Object.entries(state.drafts)) {
            if (!draft.cart.some((item) => byBatch.has(item.batchId))) continue;
            drafts[id] = {
                ...draft,
                cart: draft.cart.map((item) => {
                    const f = byBatch.get(item.batchId);
                    return f ? { ...item, ...floorsOf(f) } : item;
                }),
                updatedAt: new Date().toISOString(),
            };
        }
        return { drafts };
    }),

    applyCustomerEdit: (saved) => {
        // Not setCustomerLedger: that is "a different customer was picked" and drops the person the bill is for.
        for (const draft of Object.values(get().drafts)) {
            if (!draft.customerLedger || !ledgerHasCustomer(draft.customerLedger, saved.id)) continue;
            const customerLedger = ledgerAfterCustomerEdit(draft.customerLedger, saved);
            get().updateDraftHeader(draft.id, {
                customerLedger,
                customer: billCustomerFromLedger(customerLedger),
                patient: patientAfterCustomerEdit(draft.patient, saved),
            });
        }
    },

    setWalkInName: (name) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { walkInName: name, ...(name ? { customer: null, customerLedger: null, patient: null } : {}) });
    },

    startCounterBill: () => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { customer: null, customerLedger: null, patient: null, walkInName: null });
    },

    setPatient: (patient) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { patient });
    },

    setDoctor: (doctor) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { doctor });
    },

    setHospitalName: (name) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { hospitalName: name });
    },

    setPayment: (updates) => {
        const state = get();
        const activeId = state.activeDraftId;
        if (activeId && state.drafts[activeId]) {
            state.updateDraftHeader(activeId, { 
                payment: { ...state.drafts[activeId].payment, ...updates }
            });
        }
    },

    setScheduleHData: (data) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { scheduleHData: data });
    },

    setExtraDiscountPct: (pct) => {
        const activeId = get().activeDraftId;
        if (activeId) get().updateDraftHeader(activeId, { extraDiscountPct: Math.max(0, Math.min(100, pct)) });
    },

    setExtraDiscountRupees: (rupees) => {
        const activeId = get().activeDraftId;
        const typed = rupees > 0 ? toPaise(rupees) : undefined;
        if (activeId) get().updateDraftHeader(activeId, { extraDiscountPct: 0, extraDiscountRupees: typed });
    },

    // --- Cart Management (Scoped to Active Draft) ---

    addToCart: (draftId, item) => set((state) => {
        const id = draftId || state.activeDraftId;
        if (!id) return state;
        
        const draft = state.drafts[id];
        if (!draft) return state;
        const existingIndex = draft.cart.findIndex(i => i.batchId === item.batchId);
        
        let newCart = [...draft.cart];
        if (existingIndex >= 0) {
            const old = newCart[existingIndex];
            newCart[existingIndex] = {
                ...old,
                ...item, // Applies latest discount/rate, but we must sum the quantities below:
                qtyStrips: old.qtyStrips + item.qtyStrips,
                qtyLoose: old.qtyLoose + item.qtyLoose,
                totalQty: old.totalQty + item.totalQty,
                freeQtyStrips: (old.freeQtyStrips || 0) + (item.freeQtyStrips || 0),
                freeQtyLoose: (old.freeQtyLoose || 0) + (item.freeQtyLoose || 0),
            };
            newCart[existingIndex] = withLineAmounts(newCart[existingIndex], draft.saleType);
        } else {
            newCart = [...newCart, withLineAmounts({
                ...item,
                freeQtyStrips: item.freeQtyStrips ?? 0,
                freeQtyLoose: item.freeQtyLoose ?? 0,
                tradeDiscountAmount: item.tradeDiscountAmount ?? 0,
                gstPct: item.gstPct ?? item.gstRate
            }, draft.saleType)];
        }

        return {
            drafts: {
                ...state.drafts,
                [id]: { ...draft, cart: newCart, updatedAt: new Date().toISOString() }
            }
        };
    }),

    removeFromCart: (draftId, batchId) => set((state) => {
        const id = draftId || state.activeDraftId;
        if (!id) return state;
        const draft = state.drafts[id];
        if (!draft) return state;
        return {
            drafts: {
                ...state.drafts,
                [id]: { 
                    ...draft, 
                    cart: draft.cart.filter((item) => item.batchId !== batchId),
                    updatedAt: new Date().toISOString() 
                }
            }
        };
    }),

    updateCartItem: (draftId, batchId, updates) => set((state) => {
        const id = draftId || state.activeDraftId;
        if (!id) return state;
        const draft = state.drafts[id];
        if (!draft) return state;
        return {
            drafts: {
                ...state.drafts,
                [id]: {
                    ...draft,
                    cart: draft.cart.map((item) =>
                        item.batchId === batchId ? withLineAmounts({ ...item, ...updates }, draft.saleType) : item
                    ),
                    updatedAt: new Date().toISOString()
                }
            }
        };
    }),

    applyDiscountToItem: (draftId, batchId, discountPct) => set((state) => {
        const id = draftId || state.activeDraftId;
        if (!id) return state;
        const draft = state.drafts[id];
        if (!draft) return state;
        return {
            drafts: {
                ...state.drafts,
                [id]: {
                    ...draft,
                    cart: draft.cart.map((item) => {
                        if (item.batchId === batchId) {
                            const discountedRate = (item.saleRate ?? item.mrp) * (1 - discountPct / 100);
                            return withLineAmounts({ ...item, discountPct, rate: discountedRate }, draft.saleType);
                        }
                        return item;
                    }),
                    updatedAt: new Date().toISOString()
                }
            }
        };
    }),

    clearCart: (draftId) => set((state) => {
        if (typeof draftId !== 'string') {
            draftId = state.activeDraftId;
        } else {
            draftId = draftId || state.activeDraftId;
        }
        const id = draftId;
        if (!id) return state;
        const draft = state.drafts[id];
        if (!draft) return state;
        return {
            drafts: {
                ...state.drafts,
                [id]: {
                    ...draft,
                    cart: [],
                    customer: null,
                    customerLedger: null,
                    doctor: null,
                    hospitalName: null,
                    payment: { ...initialPayment },
                    scheduleHData: null,
                    prescriptionNo: null,
                    prescriptionImageUrl: null,
                    extraDiscountPct: 0,
                    extraDiscountRupees: undefined,
                    invoiceDate: undefined,
                    editingSaleId: undefined,
                    editingSaleUpdatedAt: undefined,
                    patient: null,
                    walkInName: null,
                    revisionAction: undefined,
                    revisionReasonCode: undefined,
                    revisionReasonText: undefined,
                    quotationId: undefined,
                    sourceQuotationNo: undefined,
                    updatedAt: new Date().toISOString()
                }
            }
        };
    }),

    // --- Computed ---

    getDraftTotals: (id) => {
        const state = get();
        const draft = state.drafts[id];
        if (!draft) return {
            subtotal: 0, discountAmount: 0, extraDiscountAmount: 0, preExtraNet: 0, taxableAmount: 0,
            cgstAmount: 0, sgstAmount: 0, cgst: 0, sgst: 0, igst: 0, roundOff: 0,
            grandTotal: 0, amountPaid: 0, amountDue: 0, itemCount: 0, totalQty: 0,
            hasScheduleH: false, requiresDoctorDetails: false
        };

        const extraDiscPct = billDiscountPctOf(draft);
        const discountFactor = extraDiscPct > 0 ? 1 - extraDiscPct / 100 : 1;
        const smartAllocations = extraDiscPct > 0
            ? distributeSmartDiscounts(draft.cart, extraDiscPct, draft.saleType || 'RETAIL', get().landingCostIncludeGst)
            : null;

        let totalTaxableValue = 0;
        let totalCgst = 0;
        let totalSgst = 0;
        let totalMrp = 0;
        let wholesaleItemDiscount = 0;
        let preExtraNet = 0;   // net after item-level rate discounts, BEFORE bill-level extra discount
        let netPayable = 0;   // net after BOTH item discounts AND extra discount
        let totalQtyCount = 0;
        let hasScheduleH = false;
        let requiresDoctorDetails = false;

        draft.cart.forEach((item, idx) => {
            const totalQty = item.totalQty || 0;
            totalQtyCount += totalQty;

            const gstDecimal = (item.gstPct ?? item.gstRate ?? 0) / 100;

            // Pre-extra-discount value of the line (after its own discount, GST included)
            const rowPreExtraNet = lineNetAmount(item, draft.saleType || 'RETAIL');
            preExtraNet += rowPreExtraNet;

            // Post-extra-discount values (with smart capping & dynamic redistribution)
            let rowNetPayable = 0;
            let rowTaxable = 0;
            let rowTotalGst = 0;

            const key = item.batchId || `item-${idx}`;
            const alloc = smartAllocations?.get(key);

            if (alloc) {
                rowNetPayable = alloc.finalRowAmount;
                rowTaxable = alloc.finalTaxable;
                rowTotalGst = Math.max(0, alloc.finalRowAmount - alloc.finalTaxable);
            } else {
                rowNetPayable = rowPreExtraNet * discountFactor;
                rowTaxable = rowNetPayable / (1 + gstDecimal);
                rowTotalGst = rowNetPayable - rowTaxable;
            }

            netPayable += rowNetPayable;
            totalTaxableValue += rowTaxable;
            totalCgst += (rowTotalGst / 2);
            totalSgst += (rowTotalGst / 2);

            // Track MRP for retail item-level discount display; in wholesale track actual line discount only
            totalMrp += (totalQty * (item.mrp || 0));
            if (draft.saleType === 'WHOLESALE') {
                wholesaleItemDiscount += Math.max(0, totalQty * ((item.saleRate || 0) - (item.rate || 0)));
            }

            if (isControlledSchedule(item.scheduleType)) {
                hasScheduleH = true;
                requiresDoctorDetails = true;
            }
        });

        // itemDiscountAmount: in retail, saving vs MRP; in wholesale, actual line discounts given
        const itemDiscountAmount = draft.saleType === 'WHOLESALE'
            ? toPaise(wholesaleItemDiscount)
            : Math.max(0, totalMrp - preExtraNet);

        // extraDiscountAmount: saving from the global bill-level extra discount %
        const extraDiscountAmount = Math.max(0, preExtraNet - netPayable);

        // The part of the bill discount that was NOT given because it would take items below cost. Compared to the paisa
        // (the split gives every paisa), so any real cut is reported.
        const askedRupees = draft.cart.length === 0 ? 0 : (draft.extraDiscountRupees || toPaise(preExtraNet * (extraDiscPct / 100)));
        const extraDiscountShortfall = Math.max(0, toPaise(askedRupees - toPaise(extraDiscountAmount)));

        // Legacy alias kept for backward compatibility
        const discountAmount = itemDiscountAmount;

        const exactTotal = totalTaxableValue + totalCgst + totalSgst;
        // to the paisa first: adding the lines up leaves noise that rounded Rs 2156.50 down to 2156
        const grandTotal = draft.saleType === 'WHOLESALE' ? toPaise(exactTotal) : Math.round(toPaise(exactTotal));
        const roundOff = toPaise(grandTotal - exactTotal);

        const amountPaid = draft.payment.amount || 0;
        const amountDue = grandTotal - amountPaid;

        return {
            subtotal: totalTaxableValue,
            discountAmount,
            extraDiscountAmount,
            extraDiscountShortfall,
            preExtraNet,
            taxableAmount: totalTaxableValue,
            cgstAmount: totalCgst,
            sgstAmount: totalSgst,
            cgst: totalCgst,
            sgst: totalSgst,
            igst: 0,
            roundOff,
            grandTotal,
            amountPaid,
            amountDue,
            itemCount: draft.cart.length,
            totalQty: totalQtyCount,
            hasScheduleH,
            requiresDoctorDetails
        };
    },

    hasScheduleHItems: (id) => {
        const state = get();
        const draft = state.drafts[id];
        if (!draft) return false;
        return draft.cart.some(item => isControlledSchedule(item.scheduleType));
    },

    cartCount: (id) => {
        const draftId = id || get().activeDraftId;
        if (!draftId) return 0;
        const draft = get().drafts[draftId];
        if (!draft) return 0;
        return draft.cart.length;
    },

    // --- Global UI Actions ---

    setEditingSaleId: (id, updatedAt) => set((state) => {
        if (!state.activeDraftId) return state;
        const draft = state.drafts[state.activeDraftId];
        return {
            drafts: {
                ...state.drafts,
                [state.activeDraftId]: { ...draft, editingSaleId: id || undefined, editingSaleUpdatedAt: id ? (updatedAt || undefined) : undefined }
            }
        };
    }),
    setEditingReturnInfo: (info) => set({ editingReturnInfo: info }),
    
    resetBilling: () => set({
        drafts: {},
        activeDraftId: null,
        isPinVerified: false,
        activeStaff: null,
        lastInvoice: null,
        editingSaleId: null,
        editingReturnInfo: null,
        revisionAction: null,
        revisionReasonCode: null,
        revisionReasonText: null,
    }),

    setDrafts: (drafts, activeId) => {
        const draftsWithSession: Record<string, DraftBill> = {};
        for (const [id, draft] of Object.entries(drafts)) {
            draftsWithSession[id] = {
                ...draft,
                localSessionId: draft.localSessionId || draft.id || uuidv4()
            };
        }
        set({
            drafts: draftsWithSession,
            activeDraftId: activeId || (Object.keys(draftsWithSession).length > 0 ? Object.keys(draftsWithSession)[0] : null)
        });
    },

    incrementBillsToday: () => set((state) => ({ billsToday: state.billsToday + 1 })),

    setBackendRateError: (batchId, errorMsg) => set((state) => ({
        backendRateErrors: { ...state.backendRateErrors, [batchId]: errorMsg }
    })),
    clearBackendRateError: (batchId) => set((state) => {
        const { [batchId]: _, ...rest } = state.backendRateErrors;
        return { backendRateErrors: rest };
    }),
    clearAllBackendRateErrors: () => set({ backendRateErrors: {} }),
    
    toggleMarginInfo: () => set((state) => ({ showMarginInfo: !state.showMarginInfo })),

    setRevisionContext: (action, reasonCode, reasonText) => set((state) => {
        if (!state.activeDraftId) return state;
        const draft = state.drafts[state.activeDraftId];
        return {
            drafts: {
                ...state.drafts,
                [state.activeDraftId]: { 
                    ...draft, 
                    revisionAction: action || undefined, 
                    revisionReasonCode: reasonCode || undefined, 
                    revisionReasonText: reasonText || undefined 
                }
            }
        };
    }),

    setActiveStaff: (staff) => set({ activeStaff: staff, isPinVerified: true }),
    clearPin: () => set({ activeStaff: null, isPinVerified: false }),
    setIsPinVerified: (verified) => set({ isPinVerified: verified }),

    setSearchQuery: (q) => set({ searchQuery: q }),
    toggleCart: () => set((state) => ({ isCartOpen: !state.isCartOpen })),
    setCustomerSelectorOpen: (open) => set({ isCustomerSelectorOpen: open }),
    setLastInvoice: (inv) => set({ lastInvoice: inv }),
        }),
        {
            name: 'mediflow-billing-drafts',
            // written once a burst of typing settles (and at once when the page is hidden or closed), not on every
            // key: every change used to serialise all open bills into localStorage synchronously (lib/debouncedStorage)
            storage: createDebouncedJSONStorage(() => localStorage),
            skipHydration: true,
            partialize: (state) => ({
                drafts: state.drafts,
                activeDraftId: state.activeDraftId,
                activeStaff: state.activeStaff,
                isPinVerified: state.isPinVerified,
                showMarginInfo: state.showMarginInfo,
                landingCostIncludeGst: state.landingCostIncludeGst,
                billsToday: state.billsToday,
            }),
            onRehydrateStorage: () => (state, error) => {
                if (error) {
                    console.warn('Billing store hydration error:', error);
                }
                useBillingStore.getState().setHasHydrated(true);
            }
        }
    )
);
if (typeof window !== 'undefined') (window as any).useBillingStore = useBillingStore;
