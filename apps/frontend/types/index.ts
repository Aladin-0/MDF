// ─── Enums / Union Types ──────────────────────────────────────────────────────

/**
 * The five roles the backend actually has (apps/accounts/models.py Staff.ROLE_CHOICES).
 * This list used to also contain 'owner' and 'cashier', which the backend never issues, so the
 * permission table carried rules for roles that cannot exist.
 */
export type StaffRole =
    | 'super_admin'
    | 'admin'
    | 'manager'
    | 'billing_staff'
    | 'view_only';

export type DrugSchedule =
  | 'OTC'
  | 'G'
  | 'H'
  | 'H1'
  | 'X'
  | 'C'
  | 'Narcotic'
  | 'Ayurvedic'
  | 'Surgical'
  | 'Cosmetic'
  | 'Veterinary';
export type DrugType = 'allopathy' | 'ayurveda' | 'homeo' | 'surgical' | 'general' | 'fmcg';
export type PaymentMode = 'cash' | 'upi' | 'card' | 'credit' | 'split' | 'ledger' | 'cheque' | 'bank_transfer';
export type SaleMode = 'strip' | 'loose' | 'bottle' | 'mixed';
export type AttendanceStatus = 'present' | 'absent' | 'late' | 'half_day' | 'holiday' | 'weekly_off';
export type PurchaseType = 'cash' | 'credit';
export type GodownLocation = 'main' | 'cold_storage' | 'secondary';
export type CreditStatus = 'active' | 'partial' | 'cleared' | 'overdue';
export type AgingBucket = 'current' | '30-60' | '60-90' | 'over90';
export type ReportPeriod =
    | 'today'
    | 'yesterday'
    | 'this_week'
    | 'last_week'
    | 'this_month'
    | 'last_month'
    | 'this_year'
    | 'custom';

// ─── API Wrappers ─────────────────────────────────────────────────────────────

export interface ApiResponse<T> {
    data: T;
    meta: { timestamp: string; version: string };
}

export interface ApiError {
    error: {
        code: string;
        message: string;
        details?: Record<string, string[]>;
    };
}

export interface PaginatedResponse<T> {
    data: T[];
    analytics?: {
        totalRevenue: number;
        totalCost: number;
        totalProfit: number;
        totalDiscount: number;
        totalBills: number;
        cashCollected: number;
        upiCollected: number;
        cardCollected: number;
        creditGiven: number;
        customerOutstanding?: number | null;
    };
    pagination: {
        page: number;
        pageSize: number;
        totalPages: number;
        totalRecords: number;
    };
}

// ─── Organization & Outlet ────────────────────────────────────────────────────

export interface Organization {
    id: string;
    name: string;
    slug: string;
    plan: 'starter' | 'pro' | 'enterprise';
    isActive: boolean;
    createdAt: string;
}

export interface Outlet {
    id: string;
    organizationId: string;
    name: string;
    address: string;
    city: string;
    state: string;
    stateCode?: string;
    pincode: string;
    gstin: string;
    drugLicenseNo: string;
    dl20b?: string;
    dl21b?: string;
    dl_number_1?: string;
    dl_number_2?: string;
    phone: string;
    logoUrl?: string;
    invoiceFooter?: string;
    upiId?: string;
    bankDetails?: string;
    terms?: string;
    isActive: boolean;
    createdAt: string;
}

// ─── Auth ─────────────────────────────────────────────────────────────────────

export interface AuthUser {
    id: string;
    name: string;
    phone: string;
    username?: string;
    email?: string;
    role: StaffRole;
    staffPin?: string;
    outletId: string;
    organizationId?: string;
    isSuperAdmin?: boolean;
    outlet: Outlet;
    avatarUrl?: string;
    maxDiscount: number;
    canEditRate: boolean;
    canViewPurchaseRates: boolean;
    canCreatePurchases: boolean;
    canAccessReports: boolean;
    /**
     * What this user may do, computed by the SERVER with the same rules its API enforces
     * (apps/core/permissions.py effective_permissions). The UI checks membership in this list.
     * Absent only on sessions cached before this field existed (lib/access.ts has a fallback).
     */
    permissions?: string[];
    canEditSales?: boolean;
    canExportGst?: boolean;
    canEditPurchases?: boolean;
    canModifyPaidPurchases?: boolean;
    canModifySettledVouchers?: boolean;
    canModifySettledReturns?: boolean;
    canEditSaleReturns?: boolean;
    canEditPurchaseReturns?: boolean;
    canEditVouchers?: boolean;
    canViewAuditHistory?: boolean;
    canVoidRecords?: boolean;
    canModifyDraftBill?: boolean;
    canModifyUnpaidBill?: boolean;
    canCorrectHeaderFields?: boolean;
    canCorrectRatesDiscounts?: boolean;
    canCorrectQuantities?: boolean;
    canCorrectCustomer?: boolean;
    canModifyBillWithReturn?: boolean;
    canModifyPaidBill?: boolean;
    canCancelAndReissueBill?: boolean;
    canViewBillRevisionHistory?: boolean;
    canManagePartners?: boolean;
}

export interface LoginPayload {
    phone: string;
    password: string;
}

export interface AuthResponse {
    access: string;
    refresh: string;
    user: AuthUser;
}

// ─── Staff ────────────────────────────────────────────────────────────────────

export interface StaffMember {
    id: string;
    outletId: string;
    name: string;
    phone: string;
    role: StaffRole;
    staffPin?: string;
    avatarUrl?: string;
    maxDiscount: number;
    canEditRate: boolean;
    canViewPurchaseRates: boolean;
    canCreatePurchases: boolean;
    canAccessReports: boolean;
    canEditSales: boolean;
    canEditPurchases: boolean;
    canExportGst: boolean;
    canModifyPaidPurchases: boolean;
    canModifySettledVouchers: boolean;
    canModifySettledReturns: boolean;
    canEditSaleReturns: boolean;
    canEditPurchaseReturns: boolean;
    canEditVouchers: boolean;
    canViewAuditHistory: boolean;
    canVoidRecords: boolean;
    canModifyDraftBill?: boolean;
    canModifyUnpaidBill?: boolean;
    canCorrectHeaderFields?: boolean;
    canCorrectRatesDiscounts?: boolean;
    canCorrectQuantities?: boolean;
    canCorrectCustomer?: boolean;
    canModifyBillWithReturn?: boolean;
    canModifyPaidBill?: boolean;
    canCancelAndReissueBill?: boolean;
    canViewBillRevisionHistory?: boolean;
    canManagePartners?: boolean;
    shiftStartTime?: string | null;
    shiftEndTime?: string | null;
    weeklyOffDay?: number | null;
    isActive: boolean;
    joiningDate: string;
    lastLogin?: string;
}

export interface StaffPinVerifyResponse {
    id: string;
    name: string;
    role: StaffRole;
    staffPin?: string;
    maxDiscount: number;
    canEditRate: boolean;
    canViewPurchaseRates?: boolean;
    canEditSales?: boolean;
    canEditPurchases?: boolean;
    canExportGst?: boolean;
    canModifyPaidPurchases?: boolean;
    canModifySettledVouchers?: boolean;
    canModifySettledReturns?: boolean;
    canEditSaleReturns?: boolean;
    canEditPurchaseReturns?: boolean;
    canEditVouchers?: boolean;
    canViewAuditHistory?: boolean;
    canVoidRecords?: boolean;
    billsToday: number;
    totalSalesToday: number;
}

export interface StaffPerformance {
    billsCount: number;
    totalSales: number;
    avgBillValue: number;
    topSellingItems: { name: string; qty: number; revenue: number }[];
    hourlyActivity: { hour: number; bills: number; sales: number }[];
}

// ─── Products ─────────────────────────────────────────────────────────────────

export interface MasterProduct {
    id: string;
    name: string;
    composition: string;
    manufacturer: string;
    category: string;
    drugType: DrugType;
    scheduleType: DrugSchedule;

    hsnCode: string;
    gstRate: number;
    // NOTE: packSize / packUnit / packType on the product are "template" defaults
    // used only when creating a new purchase. In billing, always read these from
    // the selected Batch (which freezes the config at purchase time).
    packSize?: number;
    packUnit?: string;
    packType?: string;
    /** Sent by the server: may this pack be sold loose? (see lib/packRules.ts) */
    allowsLoose?: boolean;
    /** Only on the response to a product edit: how many batches got the new pack details. */
    batchesUpdated?: number;
    barcode?: string;
    isFridge: boolean;
    isDiscontinued: boolean;
    imageUrl?: string;
    mrp: number;
    batches?: any[];
    saleRate: number;
    minQty?: number;
    reorderQty?: number;
    currentStock?: number;
}

/** The product boxes that offer options from the catalogue */
export type SuggestField = 'manufacturer' | 'composition';

/** One option for the Manufacturer / Composition boxes. A composition also carries what its products usually have (the form fills empty boxes with it). */
export interface ProductSuggestion {
    value: string;
    /** How many catalogue products use it */
    count: number;
    hsnCode?: string;
    gstRate?: number | null;
    /** Only ever a real schedule (H, H1, X ...), never OTC */
    scheduleType?: string;
}

export interface CreateProductPayload {
    name: string;
    composition?: string;
    manufacturer?: string;
    hsnCode: string;
    gstRate: number;
    packSize: number;
    packUnit: string;
    packType: string;
    scheduleType: string;
    mrp: number;
    saleRate: number;
}

export interface Batch {
    id: string;
    outletId: string;
    outletProductId: string;
    batchNo: string;
    mfgDate?: string;
    expiryDate: string;
    mrp: number;
    ptr?: number;
    pts?: number;
    landingRate?: number;
    /** The least a pack may sell for, decided by the server (retail: landing cost, else PTR, else purchase rate). */
    retailCostFloor?: number;
    /** The same for a wholesale bill (purchase rate, else PTS, else landing cost, else PTR). */
    wholesaleCostFloor?: number;
    purchaseRate: number;
    saleRate: number;
    qtyStrips: number;
    qtyLoose: number;
    packSize: number;
    packUnit: string;
    packType: string;
    /** Sent by the server: may this batch be sold loose? (see lib/packRules.ts) */
    allowsLoose?: boolean;
    rackLocation?: string;
    isActive: boolean;
    createdAt: string;
}

export interface ProductSearchResult extends MasterProduct {
    outletProductId: string;
    totalStock: number;
    stockDisplayText?: string;
    nearestExpiry: string;
    isLowStock: boolean;
    batches: Batch[];
    hasStock: boolean;
    totalQtyStrips: number;
    totalQtyLoose: number;
    totalMeasured?: number;
    availableBatches?: Batch[];
    /** Only on a substitutes lookup: does this brand match the original's strength / dosage form? (null = the name does not say) */
    substitute?: { sameStrength: boolean | null; sameForm: boolean | null };
    /** Only on a price search (L+175): the batch price the typed number matched (can differ from the catalogue MRP) */
    matchedMrp?: number | null;
}

// ─── Customer & Doctor ────────────────────────────────────────────────────────

export interface Customer {
    id: string;
    outletId: string;
    name: string;
    phone: string;
    address?: string;
    dob?: string;
    gstin?: string;
    state?: string;
    stateCode?: string;
    customerType?: 'RETAIL' | 'WHOLESALE';
    dlNo20b?: string;
    dlNo21b?: string;
    dlExpiry?: string;
    fixedDiscount: number;
    creditLimit: number;
    outstanding: number;
    totalPurchases: number;
    isChronic: boolean;
    isActive?: boolean;
    ledgerId?: string;
    createdAt: string;
    // Family / shared accounts: a member bills through `accountId` and their money (outstanding, creditLimit) is the account's.
    email?: string;
    isFamilyAccount?: boolean;
    /** A purely shared account record (no single owner) as opposed to a person who owns an account with members. */
    isSharedAccountRecord?: boolean;
    isFamilyMember?: boolean;
    accountId?: string | null;
    accountName?: string | null;
    relationship?: string;
    gender?: string;
    age?: number | null;
    memberCount?: number;
}

export interface Doctor {
    id: string;
    outletId: string;
    name: string;
    phone: string;
    regNo: string;
    degree?: string;
    qualification?: string;
    specialty?: string;
    hospitalName?: string;
    address?: string;
    isActive: boolean;
}

export interface RegularMedicine {
    productId: string;
    name: string;
    qty: number;
    frequency: 'Daily' | 'Weekly' | 'Monthly';
}

export interface CustomerFull extends Customer {
    bloodGroup?: string;
    allergies: string[];
    chronicConditions: string[];
    preferredDoctorId?: string;
    preferredDoctor?: Doctor;
    regularMedicines: RegularMedicine[];
    lastRefillDate?: string;
    nextRefillDue?: string;
    totalVisits: number;
    notes?: string;
}

export interface CustomerPurchaseSummary {
    invoiceId: string;
    date: string;
    total: number;
    items: number;
    billedBy: string;
    paymentMode: PaymentMode;
}

export interface CustomerFilters {
    search?: string;
    isChronic?: boolean;
    hasOutstanding?: boolean;
    sortBy?: 'name' | 'totalPurchases' | 'lastVisit' | 'outstanding' | 'nextRefill';
    sortOrder?: 'asc' | 'desc';
}

export interface RefillAlert {
    customer: CustomerFull;
    medicines: RegularMedicine[];
    daysOverdue: number;
    nextRefillDue: string;
}

// ─── Cart & Billing ───────────────────────────────────────────────────────────

export interface CartItem {
    batchId: string;
    productId: string;
    name: string;
    composition?: string;
    manufacturer?: string;
    packSize: number;
    packUnit: string;
    packType?: string;
    requiresPrescription?: boolean;
    batchNo: string;
    expiryDate: string;
    scheduleType: DrugSchedule;
    mrp: number;
    ptr?: number;
    pts?: number;
    saleRate?: number;
    landingRate?: number;
    /** The least a pack may sell for, decided by the server (retail: landing cost, else PTR, else purchase rate). */
    retailCostFloor?: number;
    /** The same for a wholesale bill (purchase rate, else PTS, else landing cost, else PTR). */
    wholesaleCostFloor?: number;
    rate: number;
    hsn?: string;
    qtyStrips: number;
    qtyLoose: number;
    totalQty: number;
    saleMode: SaleMode;
    discountPct: number;
    discountType?: 'percentage' | 'amount';
    discountAmount?: number;
    tradeDiscountAmount?: number;
    gstRate: number;
    gstPct?: number; // Used synonymously or as a backend alias
    taxableAmount: number;
    gstAmount: number;
    totalAmount: number;
    freeQtyStrips?: number;
    freeQtyLoose?: number;
    purchaseRate?: number;
    landingCost?: number;
    freight?: number;       // per-unit freight cost (from purchase) — used for floor rate calculation
    batchAvailabilityStatus?: 'AVAILABLE' | 'LOW_STOCK' | 'BATCH_EXPIRED' | 'BATCH_UNAVAILABLE';
    availableStock?: number;
}

export interface PaymentSplit {
    method: PaymentMode;
    amount: number;
    cashTendered?: number;
    cashReturned?: number;
    upiRef?: string;
    cardLast4?: string;
    cardType?: string;
    creditGiven?: number;
    splitBreakdown?: {
        cash: number;
        upi: number;
        card: number;
        credit: number;
    };
    ledgerNote?: string;
    ledgerCustomerId?: string | null;
}

export interface BillTotals {
    subtotal: number;
    discountAmount: number;
    extraDiscountAmount: number;   // what the bill discount really takes off
    extraDiscountShortfall?: number; // asked for but not given: it would take items below cost
    preExtraNet: number;        // Net payable before the global bill discount is applied
    taxableAmount: number;
    cgstAmount: number;
    sgstAmount: number;
    cgst: number;
    sgst: number;
    igst: number;
    roundOff: number;
    grandTotal: number;
    amountPaid: number;
    amountDue: number;
    itemCount: number;
    totalQty: number;
    hasScheduleH: boolean;
    requiresDoctorDetails: boolean;
}

export type DraftStatus = 'active' | 'draft' | 'held' | 'rx_pending' | 'payment_pending';

export interface DraftBill {
    id: string;
    localSessionId?: string;
    documentMode: 'invoice' | 'quotation';
    saleType: 'RETAIL' | 'WHOLESALE';
    billingBasis: 'MRP' | 'PTR' | 'PTS';
    transporterId?: string;
    vehicleNo?: string;
    transDistance?: number | '';
    transMode?: number;
    vehicleType?: string;
    placeOfSupply?: string;
    isInterstate?: boolean;
    invoiceDate?: string;
    quotationId?: string;
    sourceQuotationNo?: string;
    sourceInvoiceId?: string;
    sourceInvoiceNo?: string;
    validUntil?: string;
    customer: Customer | null;
    customerLedger: Ledger | null;
    doctor: Doctor | null;
    hospitalName: string | null;
    prescriptionNo: string | null;
    scheduleHData: ScheduleHData | null;
    prescriptionImageUrl: string | null;
    removePrescriptionImage?: boolean;
    cart: CartItem[];
    payment: PaymentSplit;
    extraDiscountPct: number;        // bill discount typed as a percent (read the effective one through lib/billDiscount)
    extraDiscountRupees?: number;    // bill discount typed in rupees: while set, it IS the discount
    status: DraftStatus;
    saveStatus?: 'saving' | 'saved' | 'error' | 'offline';
    isSavedOnServer?: boolean;
    lastSavedAt?: string;
    createdAt: string;
    updatedAt: string;
    editingSaleId?: string;
    /** Version stamp of the bill when it was loaded for editing; sent back so a stale edit is refused (409). */
    editingSaleUpdatedAt?: string;
    /** Who the medicine is for when the bill goes to a shared family account. */
    patient?: FamilyMember | null;
    /** Non-valued customer: a name only (no mobile, no profile), printed on the bill. */
    walkInName?: string | null;
    revisionAction?: string;
    revisionReasonCode?: string;
    revisionReasonText?: string;
}

export interface ScheduleHData {
    patientName: string;
    patientAge: number;
    patientAddress: string;
    doctorName: string;
    doctorRegNo: string;
    prescriptionNo: string;
}

export interface SaleInvoice {
    id: string;
    outletId: string;
    invoiceNo: string;
    invoiceDate: string;
    quotationNo?: string;
    placeOfSupply?: string;
    customerId?: string;
    customer?: Customer;
    doctorId?: string;
    doctorName?: string;
    hospitalName?: string;
    prescriptionNo?: string;
    subtotal: number;
    discountAmount: number;
    extraDiscountPct?: number;
    extraDiscountRupees?: number | null;   // bill discount typed in rupees; null = typed as a percent
    taxableAmount: number;
    cgstAmount: number;
    sgstAmount: number;
    igstAmount: number;
    cgst: number;
    sgst: number;
    igst: number;
    roundOff: number;
    grandTotal: number;
    paymentMode: PaymentMode;
    cashPaid: number;
    upiPaid: number;
    cardPaid: number;
    bankPaid?: number;
    chequePaid?: number;
    creditGiven: number;
    amountPaid: number;
    amountDue: number;
    payments?: Array<{
        method: string;
        amount: number;
        referenceNo?: string;
    }>;
    isReturn: boolean;
    saleType?: 'RETAIL' | 'WHOLESALE';
    billingBasis?: 'MRP' | 'PTR' | 'PTS';
    transporterId?: string;
    vehicleNo?: string;
    transDistance?: number;
    transMode?: number;
    vehicleType?: string;
    irn?: string;
    qr_code?: string;
    eway_bill_no?: string;
    eway_bill_status?: string;
    billedBy: string;
    billedByName: string;
    itemsCount?: number;
    items: CartItem[];
    /** Voided (the original of a cancel-and-reissue): listed so its number is never missing, but not counted as sales. */
    isCancelled?: boolean;
    isModified?: boolean;
    revisionCount?: number;
    createdAt: string;
    doctorHospitalName?: string;
    doctorAddress?: string;
    doctorQualification?: string;
    doctorRegNo?: string;
    doctorDegree?: string;
    doctorSpecialty?: string;
    patientName?: string;
    patientAddress?: string;
    /** Family accounts: the person the bill was for (the customer is then the shared account). */
    patientId?: string | null;
    patientMemberName?: string | null;
    walkInName?: string | null;
    outlet?: Outlet;
}

export interface Quotation {
    id: string;
    outletId: string;
    quotationNo: string;
    quotationDate: string;
    validUntil?: string;
    status: 'draft' | 'saved' | 'converted' | 'expired' | 'cancelled';
    customerId?: string;
    customer?: Customer;
    customerNameOverride?: string;
    customerPhoneOverride?: string;
    doctorName?: string;
    hospitalName?: string;
    notes?: string;
    
    subtotal: number;
    discountAmount: number;
    extraDiscountPct: number;
    taxableAmount: number;
    cgstAmount: number;
    sgstAmount: number;
    igstAmount: number;
    roundOff: number;
    grandTotal: number;
    
    convertedToInvoiceId?: string;
    convertedAt?: string;
    
    createdBy?: string;
    createdAt: string;
    updatedAt: string;
    items: QuotationItem[];
}

export interface QuotationItem {
    id: string;
    quotationId: string;
    medicineName: string;
    batchId?: string;
    batchNo?: string;
    expiryDate?: string;
    packSize: number;
    qtyStrips: number;
    qtyLoose: number;
    mrp: number;
    saleRate: number;
    rate: number;
    discountPct: number;
    gstRate: number;
    taxableAmount: number;
    gstAmount: number;
    totalAmount: number;
}

export interface SaleInvoiceSummary {
    patientId?: string | null;
    patientMemberName?: string | null;
    walkInName?: string | null;
    id: string;
    invoiceNo: string;
    invoiceDate: string;
    grandTotal: number;
    amountPaid: number;
    amountDue: number;
    paymentMode: 'cash' | 'upi' | 'card' | 'credit' | 'split';
    isReturn: boolean;
    itemsCount: number;
    billedByName?: string;
}

export interface SaleItemDetail {
    id: string;
    productName: string;
    qtyStrips: number;
    qtyLoose: number;
    totalQty: number;
    rate: number;
    discountPct: number;
    totalAmount: number;
    packSize?: number;
    packUnit?: string;
    packType?: string;
    batchNo?: string;
    expiryDate?: string;
    gstRate?: number;
    hsnCode?: string;
    b_qty?: number;
    f_qty?: number;
    ptr?: number;
    pts?: number;
    purchaseRate?: number;
    landingRate?: number;
    /** The least a pack may sell for, decided by the server (retail: landing cost, else PTR, else purchase rate). */
    retailCostFloor?: number;
    /** The same for a wholesale bill (purchase rate, else PTS, else landing cost, else PTR). */
    wholesaleCostFloor?: number;
    igstAmount?: number;
}

// ─── Credit ───────────────────────────────────────────────────────────────────

export interface CreditAccount {
    id: string;
    customerId: string;
    customer: Customer;
    outletId: string;
    creditLimit: number;
    totalOutstanding: number;
    totalBorrowed: number;
    totalRepaid: number;
    status: CreditStatus;
    lastTransactionDate?: string;
    createdAt: string;
}

export interface CreditTransaction {
    id: string;
    creditAccountId: string;
    customerId: string;
    invoiceId?: string;
    type: 'debit' | 'credit';
    amount: number;
    description: string;
    balanceAfter: number;
    recordedBy: string;
    createdAt: string;
    date?: string;
}

export interface CreditAgingSummary {
    current: { count: number; amount: number };
    days30to60: { count: number; amount: number };
    days60to90: { count: number; amount: number };
    over90: { count: number; amount: number };
    totalOverdue: { count: number; amount: number };
    totalOutstanding: { count: number; amount: number };
}

export interface RecordCreditPaymentPayload {
    amount: number;
    mode: PaymentMode;
    reference?: string;
    notes?: string;
    paymentDate: string;
}

// ─── Distributor ──────────────────────────────────────────────────────────────

export interface Distributor {
    id: string;
    outletId: string;
    name: string;
    gstin?: string;
    drugLicenseNo?: string;
    foodLicenseNo?: string;
    phone: string;
    email?: string;
    address: string;
    city: string;
    state: string;
    creditDays: number;
    openingBalance?: number;
    currentBalance?: number;
    balanceType?: 'CR' | 'DR';
    isActive: boolean;
}

export interface DistributorLedgerEntry {
    id: string;
    date: string;
    type: 'purchase' | 'payment';
    invoiceNo: string;
    amount: number;
    balanceAfter: number;
    description: string;
}

// ─── Purchase Item Form Data (UI-only) ────────────────────────────────────────

export interface PurchaseItemFormData {
    productId: string;
    productName: string;
    isCustom: boolean;
    hsnCode: string;
    batchNo: string;
    expiryDate: string;
    /** Units in one pack of what the supplier delivered (PKG). '' until it is known: never silently 1. */
    pkg: number;
    /** The catalogue's pack size for this product when the line was filled (the line may legitimately differ; the screen says when it does) */
    catalogPkg?: number;
    packUnitLabel?: string;
    qty: number;
    freeQty: number;

    purchaseRate: number;
    freightPerUnit: number;
    otherCostPerUnit: number;
    discountPct: number;
    cashDiscountPct: number;
    gstRate: number;
    cess: number;
    mrp: number;
    ptr: number;
    pts: number;
    saleRate: number;

    // Invoice-scan (OCR) context — present only on rows filled from a scanned bill.
    /** Product name exactly as printed on the bill; sent on save so the match is learned. */
    ocrOriginalName?: string;
    /** 0..1 confidence of the automatic catalogue match (1 = learned from an earlier correction). */
    ocrMatchConfidence?: number;
    /** Catalogue candidates offered when the scan could not decide on its own. */
    ocrSuggestions?: OcrProductSuggestion[];
    /** Where this row is on the scanned (straightened) page, for "View on bill". */
    ocrRowBox?: { page: number; box: number[] } | null;
    /** Set when this row's values were not found on its own printed line (possible row shift). */
    ocrRowNote?: string;
}

export interface OcrProductSuggestion {
    id: string;
    name: string;
    packSize?: number | null;
    packUnit?: string | null;
    hsnCode?: string | null;
    gstRate?: number | null;
    mrp?: number | null;
}

// ─── Purchase Item ────────────────────────────────────────────────────────────

export interface PurchaseItem {
    id: string;
    purchaseId: string;
    masterProductId: string | null;
    customProductName: string | null;
    isCustomProduct: boolean;
    product?: MasterProduct;        // joined on read, omitted on write

    // Identification
    hsnCode?: string;               // GST/GSTR-2 compliance
    batchNo: string;
    expiryDate: string;             // yyyy-MM-dd

    // Quantity
    pkg: number;                    // pack size (e.g. 10 tabs/strip)
    qty: number;                    // number of packs purchased
    actualQty: number;              // pkg × qty — units added to inventory
    freeQty: number;

    packUnitLabel?: string;

    // Pricing
    purchaseRate: number;
    discountPct: number;            // trade discount %
    cashDiscountPct: number;        // CD / cash discount %
    gstRate: number;
    cess: number;                   // cess % (special category items)
    mrp: number;
    ptr: number;                    // Price to Retailer
    pts: number;                    // Price to Stockist
    saleRate: number;

    // Computed amounts (stored for reporting / audit)
    taxableAmount: number;
    gstAmount: number;
    cessAmount: number;
    totalAmount: number;
}

// ─── Purchase Invoice ─────────────────────────────────────────────────────────

export interface PurchaseInvoice {
    id: string;
    outletId: string;
    distributorId: string;
    distributor?: Distributor;      // joined on read

    invoiceNo: string;
    invoiceDate: string;            // yyyy-MM-dd
    dueDate?: string;               // undefined for cash purchases

    // Bill amounts
    subtotal: number;               // goods value = sum(qty × pkg × rate)
    discountAmount: number;         // trade discount + cash discount combined
    invoiceDiscount: number;        // global invoice discount
    taxableAmount: number;          // subtotal − discountAmount - invoiceDiscount
    gstAmount: number;              // total SGST+CGST or IGST
    cessAmount: number;             // cess on applicable items
    freight: number;                // transport / freight charges
    roundOff: number;               // penny rounding (±)
    ledgerAdjustment?: number;      // signed: negative = Add to total, positive = Subtract
    ledgerNote?: string;            // optional note for the ledger adjustment
    grandTotal: number;             // taxable + gst + cess + freight + roundOff

    // Payment
    amountPaid: number;
    outstanding: number;            // grandTotal − amountPaid
    paymentMode?: PaymentMode;
    purchaseType?: 'cash' | 'credit';
    cashPaid?: number;
    upiPaid?: number;
    cardPaid?: number;
    bankPaid?: number;
    chequePaid?: number;
    creditGiven?: number;
    payments?: Array<{
        method: string;
        amount: number;
        referenceNo?: string;
    }>;
    
    status: 'DRAFT' | 'POSTED' | 'SAVED';

    isModified?: boolean;
    revisionCount?: number;

    createdAt: string;
}

// ─── Purchase Invoice Full (with relations) ───────────────────────────────────

export interface PurchaseInvoiceFull extends PurchaseInvoice {
    items: PurchaseItem[];
    createdByName: string;
    purchaseType: PurchaseType;
    purchaseOrderRef?: string;
    godown: GodownLocation | string; // string fallback for custom godowns
    notes?: string;
    ocrData?: any;
    /** Scan drafts only: when the draft (and its photos) is removed if nobody saves it. */
    autoDeleteAt?: string | null;
    // Party ledger — resolved from distributor link on read
    partyLedgerId?: string | null;
    partyLedger?: {
        id: string;
        name: string;
        group: string;
        currentBalance: number;
        state?: string;
    } | null;
    paymentStatus?: 'pending' | 'partial' | 'paid';
}

// ─── Purchase Payloads ────────────────────────────────────────────────────────

export interface CreatePurchaseItemPayload {
    masterProductId: string | null;
    customProductName: string | null;
    isCustomProduct: boolean;
    hsnCode?: string;
    batchNo: string;
    expiryDate: string;
    pkg: number;
    qty: number;
    actualQty: number;              // pkg × qty — pre-computed on client
    freeQty: number;

    purchaseRate: number;
    baseLandingRate?: number;
    freightPerUnit: number;
    otherCostPerUnit: number;
    discountPct: number;
    cashDiscountPct: number;
    gstRate: number;
    cess: number;
    mrp: number;
    ptr: number;
    pts: number;
    saleRate: number;
    taxableAmount: number;
    gstAmount: number;
    cessAmount: number;
    totalAmount: number;
}

export interface CreatePurchasePayload {
    outletId: string;
    partyLedgerId: string;
    purchaseType: PurchaseType;
    invoiceNo: string;
    invoiceDate: string;
    dueDate?: string;
    purchaseOrderRef?: string;
    godown?: GodownLocation | string;
    freight: number;
    notes?: string;

    // Bill-level totals (pre-computed on client, stored as-is)
    subtotal: number;
    discountAmount: number;
    invoiceDiscount: number;
    taxableAmount: number;
    gstAmount: number;
    cessAmount: number;
    roundOff: number;
    ledgerAdjustment: number;
    ledgerNote?: string;
    grandTotal: number;

    items: CreatePurchaseItemPayload[];
}

export interface PurchaseOrderFilters {
    search?: string;
    distributorId?: string;
    startDate?: string;
    endDate?: string;
    status?: string;
}

export interface PurchaseOrderSummary {
    id: string;
    poNumber: string;
    status: 'SAVED' | 'SENT' | 'PARTIAL' | 'COMPLETED' | 'CANCELLED' | string;
    distributorName: string;
    orderDate: string;
    totalAmount: number;
}

// ─── Attendance ───────────────────────────────────────────────────────────────

export interface AttendanceRecord {
    id: string;
    staffId: string;
    staff?: StaffMember;
    outletId: string;
    date: string;
    checkInTime?: string;
    checkInPhotoUrl?: string;
    checkInPhoto?: string;
    checkOutTime?: string;
    checkOutPhotoUrl?: string;
    checkOutPhoto?: string;
    workingHours?: number;
    status: AttendanceStatus;
    isLate: boolean;
    lateByMinutes?: number;
    earlyLeaveMinutes?: number;
    notes?: string;
    markedBy?: string;
}

export interface AttendanceSummary {
    staffId: string;
    staffName: string;
    month: number;
    year: number;
    totalWorkingDays: number;
    presentDays: number;
    absentDays: number;
    lateDays: number;
    halfDays: number;
    totalHoursWorked: number;
    avgCheckInTime: string;
    attendancePct: number;
}

export interface KioskCheckPayload {
    staffId: string;
    type: 'check_in' | 'check_out';
    photoBase64?: string;
    outletId: string;
}

export interface MonthlyAttendanceFilter {
    staffId?: string;
    month: number;
    year: number;
    outletId: string;
}

// ─── Dashboard ────────────────────────────────────────────────────────────────

export interface DashboardTotals {
    totalSales: number;
    totalBills: number;
    netSales: number;
    salesReturnAmount: number;
    cashCollected: number;
    upiCollected: number;
    cardCollected: number;
    creditGiven: number;
}

export interface DashboardKPI extends DashboardTotals {
    date: string;
    startDate?: string;
    endDate?: string;
    salesReturnCount?: number;
    totalDiscount: number;
    totalGst: number;
    /** What customers owe in total right now (not just credit given in this period). */
    outstandingCredit?: number;
    /** Null unless the user may see purchase rates (or there was nothing to measure). */
    grossProfit?: number | null;
    grossMarginPct?: number | null;
    /** The same totals for the period right before this one, of the same length: for trends. */
    previous?: Partial<DashboardTotals>;
    previousStartDate?: string;
    previousEndDate?: string;
    topSellingItems: {
        productId?: string;
        name: string;
        qty: number;
        qtyLoose?: number;
        revenue: number;
    }[];
    staffLeaderboard: {
        staffId: string;
        id?: string;
        name: string;
        role?: StaffRole;
        avatarUrl?: string;
        billsCount: number;
        totalSales: number;
    }[];
    hourlySales: {
        hour: string;
        bills: number;
        sales: number;
    }[];
    paymentBreakdown: {
        cash: number;
        upi: number;
        card: number;
        credit: number;
    };
    alerts?: DashboardAlerts;
}

export interface DashboardAlerts {
    /** A short list (the worst first) and, in `counts`, how many there really are. */
    lowStock: {
        productId?: string;
        productName?: string;
        batch?: { productName: string; batchNumber: string; expiryDate: string };
        currentStock: number;
        reorderLevel: number;
    }[];
    expiringSoon: {
        productId?: string;
        batch: { productName: string; batchNumber: string; expiryDate: string };
        /** Negative when the batch has already expired. */
        daysUntilExpiry: number;
    }[];
    overdueAccounts: {
        customerId: string;
        customerName: string;
        outstandingAmount: number;
        daysOverdue: number;
    }[];
    counts?: {
        lowStock: number;
        expiringSoon: number;
        overdueAccounts: number;
        overdueAmount: number;
    };
}

// ─── Stock ────────────────────────────────────────────────────────────────────

export interface StockFilters {
    search?: string;
    scheduleType?: DrugSchedule | 'all';
    lowStock?: boolean;
    expiringSoon?: boolean;
    category?: string;
    manufacturer?: string;
    sortBy?: 'name' | 'stock' | 'expiry' | 'mrp';
    sortOrder?: 'asc' | 'desc';
}

export interface StockAdjustmentPayload {
    batchId: string;
    adjustmentType: 'damage' | 'theft' | 'correction' | 'return_from_patient';
    qtyChange: number;
    reason: string;
    adjustedBy: string;
}

export interface ExpiryReportItem {
    product: MasterProduct;
    batch: Batch;
    daysRemaining: number;
}

// ─── Reports ──────────────────────────────────────────────────────────────────

export interface DateRangeFilter {
    from: string;
    to: string;
    period: ReportPeriod;
}

export interface SalesReportRow {
    date: string;
    invoiceCount: number;
    totalSales: number;
    totalDiscount: number;
    totalTax: number;
    netSales: number;
    cashSales: number;
    upiSales: number;
    cardSales: number;
    creditSales: number;
}

export interface GSTReportRow {
    hsnCode: string;
    productName: string;
    taxableAmount: number;
    cgstRate: number;
    cgstAmount: number;
    sgstRate: number;
    sgstAmount: number;
    totalTax: number;
    totalAmount: number;
}

export interface GSTSummary {
    period: DateRangeFilter;
    outletGstin: string;
    outletName: string;
    rows: GSTReportRow[];
    totals: {
        taxableAmount: number;
        cgstAmount: number;
        sgstAmount: number;
        totalTax: number;
        totalAmount: number;
    };
    gstSlabBreakup: {
        rate: number;
        taxableAmount: number;
        taxAmount: number;
    }[];
}

export interface StockValuationRow {
    productId: string;
    productName: string;
    composition: string;
    batchNo: string;
    expiryDate: string;
    qtyStrips: number;
    purchaseRate: number;
    mrp: number;
    saleRate: number;
    stockValue: number;
    mrpValue: number;
}

export interface ExpiryReportRow {
    productName: string;
    batchNo: string;
    expiryDate: string;
    daysRemaining: number;
    qtyStrips: number;
    mrp: number;
    stockValue: number;
    distributorName: string;
}

export interface StaffReportRow {
    staffId: string;
    staffName: string;
    role: StaffRole;
    billsCount: number;
    totalSales: number;
    avgBillValue: number;
    totalDiscount: number;
    avgDiscountPct: number;
    cashBills: number;
    creditBills: number;
}

export interface PurchaseReportRow {
    date: string;
    invoiceNo: string;
    distributorName: string;
    itemCount: number;
    subtotal: number;
    discountAmount: number;
    taxAmount: number;
    grandTotal: number;
    amountPaid: number;
    outstanding: number;
}

export interface ReportSummaryCard {
    label: string;
    value: string;
    change?: number;
    changeLabel?: string;
    trend?: 'up' | 'down' | 'flat';
    color?: string;
}

// ─── Chain / Multi-outlet ──────────────────────────────────────────────────────

export interface OrganizationSummary {
    id: string;
    name: string;
    slug: string;
    plan: 'starter' | 'pro' | 'enterprise';
    masterGstin: string;
    phone: string;
    email: string;
    outletCount: number;
}

export interface ChainOutletRow {
    id: string;
    name: string;
    city: string;
    state: string;
    periodSales: number;
    periodInvoices: number;
    todaySales: number;
}

export interface ChainDashboard {
    organization: { id: string; name: string };
    period: { from: string; to: string };
    totalSales: { total: number; invoices: number };
    todaySales: { total: number; invoices: number };
    totalPurchases: { total: number; invoices: number };
    totalPayables: number;
    totalReceivables: number;
    outlets: ChainOutletRow[];
}

// ─── Balance Sheet ─────────────────────────────────────────────────────────────

export interface BalanceSheet {
    asOfDate: string;
    assets: {
        currentStock: number;
        receivables: number;
        cashAndBank: number;
        totalAssets: number;
        breakdown: { batchCount: number; customersWithOutstanding: number };
    };
    liabilities: {
        payables: number;
        totalLiabilities: number;
        breakdown: { distributorsWithOutstanding: number };
    };
    netWorth: number;
}

// ─── GSTR-2A Reconciliation ────────────────────────────────────────────────────

export interface GSTR2AInvoiceRow {
    supplierGstin: string;
    supplierName: string;
    invoiceNo: string;
    invoiceDate: string;
    totalAmount: number;
    gstAmount: number;
    gstr2aAmount?: number;
    variance?: number;
}

export interface GSTR2AReconciliation {
    gstin: string;
    period: { from: string; to: string };
    summary: {
        ourInvoices: number;
        gstr2aInvoices: number;
        matched: number;
        ourOnly: number;
        gstr2aOnly: number;
        totalOurAmount: number;
        totalGstr2aAmount: number;
        totalVariance: number;
    };
    matched: GSTR2AInvoiceRow[];
    ourOnly: GSTR2AInvoiceRow[];
    gstr2aOnly: GSTR2AInvoiceRow[];
    note: string;
}

// ─── Settings ─────────────────────────────────────────────────────────────────

export interface PrintColumn {
    id: string;
    label: string;
    isVisible: boolean;
    order: number;
    width: string;
}

export interface PrintHeaderConfig {
    showLogo: boolean;
    showDrugLicense: boolean;
    showGstin: boolean;
    customText: string;
    phone?: string;
    address?: string;
    gstin?: string;
    dl20b?: string;
    dl21b?: string;
}

export interface PrintFooterConfig {
    bankDetails: string;
    terms: string;
    upiId?: string;
    billedBy?: string;
}

export interface PrintSettingsConfig {
    template: 'A4' | 'Thermal_80mm' | 'Thermal_58mm';
    columns: PrintColumn[];
    header: PrintHeaderConfig;
    footer: PrintFooterConfig;
    billedBy?: string;
}

export interface OutletSettings {
    outletName: string;
    outletAddress: string;
    outletCity: string;
    outletState: string;
    outletPincode: string;
    outletPhone: string;
    outletEmail: string;
    outletGstin: string;
    outletDrugLicenseNo: string;
    outletLogoUrl: string | null;
    invoiceFooter: string;
    invoiceHeader: string;
    printSettingsRetail?: PrintSettingsConfig;
    printSettingsWholesale?: PrintSettingsConfig;
}

export interface GSTSettings {
    gstType: 'intrastate' | 'interstate';
    enableGST: boolean;
    defaultGSTRate: number;
    roundOffInvoice: boolean;
    showGSTBreakup: boolean;
    outletStateCode: string;
    enableEwayBill: boolean;
    enableEinvoice: boolean;
}

/** The paper a sale invoice is printed on (see components/print/InvoicePrintSheet). */
export type InvoicePaper = 'a4' | 'half-wide' | 'half-narrow';

export interface PrinterSettings {
    printerType: 'a4' | 'thermal' | 'thermal_80mm';
    invoicePaper: InvoicePaper;
    thermalWidth: '58mm' | '80mm';
    autoPrintAfterBill: boolean;
    printCopies: number;
}

export interface BillingSettings {
    defaultDiscountPct: number;
    allowNegativeStock: boolean;
    requirePinForEveryBill: boolean;
    pinSessionTimeoutMins: number;
    enableLooseTablets: boolean;
    defaultQuantityMode: 'strip' | 'loose';
    enableCreditSales: boolean;
    creditWarningThresholdPct: number;
    enableWhatsAppReceipt: boolean;
}

export interface AttendanceSettings {
    attendanceGraceMinutes: number;
    kioskPhotoCapture: boolean;
    kioskAutoResetSeconds: number;
    enableAttendance: boolean;
    workingHoursPerDay: number;
    allowedAttendanceIps?: string;
    attendanceLatitude?: string;
    attendanceLongitude?: string;
    attendanceRadiusMeters?: number;
}

export interface NotificationSettings {
    notifyLowStock: boolean;
    lowStockThreshold: number;
    notifyExpiryDays: number;
    notifyOverdueCredit: boolean;
    notifyRefillDue: boolean;
    whatsappNotifications: boolean;
}

export interface AppPreferences {
    theme: 'light' | 'dark' | 'system';
    language: 'en' | 'hi' | 'mr';
    dateFormat: string;
    compactMode: boolean;
    sidebarCollapsed: boolean;
}

// ─── Constants ────────────────────────────────────────────────────────────────

// ─── Accounts & Payments ──────────────────────────────────────────────────────

export type ExpenseHead =
    | 'rent'
    | 'salary'
    | 'electricity'
    | 'transport'
    | 'maintenance'
    | 'marketing'
    | 'other';

export type LedgerEntityType = 'distributor' | 'customer' | 'cash' | 'bank';

export type LedgerEntryType =
    | 'purchase'
    | 'payment'
    | 'sale'
    | 'receipt'
    | 'debit_note'
    | 'credit_note'
    | 'expense'
    | 'opening_balance';

export interface PaymentAllocation {
    purchaseInvoiceId: string;
    invoiceNo: string;
    invoiceDate: string;
    invoiceTotal: number;
    currentOutstanding: number;
    allocatedAmount: number;
}

export interface PaymentEntry {
    id: string;
    outletId: string;
    distributorId: string;
    distributor?: Distributor;
    date: string;
    totalAmount: number;
    paymentMode: PaymentMode;
    referenceNo?: string;
    notes?: string;
    allocations: PaymentAllocation[];
    createdBy: string;
    createdAt: string;
}

export interface CreatePaymentPayload {
    distributorId: string;
    date: string;
    totalAmount: number;
    paymentMode: PaymentMode;
    referenceNo?: string;
    notes?: string;
    allocations: { purchaseInvoiceId: string; allocatedAmount: number }[];
}

export interface ReceiptAllocation {
    saleInvoiceId: string;
    invoiceNo: string;
    invoiceDate: string;
    invoiceTotal: number;
    currentOutstanding: number;
    allocatedAmount: number;
}

export interface ReceiptEntry {
    id: string;
    outletId: string;
    customerId: string;
    customer?: Customer;
    date: string;
    totalAmount: number;
    paymentMode: PaymentMode;
    referenceNo?: string;
    notes?: string;
    allocations: ReceiptAllocation[];
    createdBy: string;
    createdAt: string;
}

export interface CreateReceiptPayload {
    date?: string;
    totalAmount: number;
    customerId?: string;
    doctorId?: string;
    hospitalName?: string;
    prescriptionNo?: string;
    paymentMode: PaymentMode;
    referenceNo?: string;
    notes?: string;
    allocations: { saleInvoiceId: string; allocatedAmount: number }[];
}

export interface ExpenseEntry {
    id: string;
    outletId: string;
    date: string;
    expenseHead: ExpenseHead;
    customHead?: string;
    amount: number;
    paymentMode: PaymentMode;
    notes?: string;
    createdBy: string;
    createdAt: string;
}

export interface CreateExpensePayload {
    date: string;
    expenseHead: ExpenseHead;
    customHead?: string;
    amount: number;
    paymentMode: PaymentMode;
    notes?: string;
}

export interface LedgerEntry {
    id: string;
    date: string;
    entryType: LedgerEntryType;
    referenceNo: string;
    description: string;
    debit: number;
    credit: number;
    balance: number;
}

export interface DistributorOutstanding {
    distributorId: string;
    name: string;
    gstin?: string;
    phone?: string;
    totalBills: number;
    paidBills: number;
    overdueBills: number;
    totalOutstanding: number;
    overdueAmount: number;
    oldestDueDate?: string;
}

export interface CustomerOutstanding {
    customerId: string;
    name: string;
    phone?: string;
    totalBills: number;
    totalOutstanding: number;
    overdueAmount: number;
}

// ─── Constants ────────────────────────────────────────────────────────────────

export const INDIAN_STATES = [
    { code: '01', name: 'Jammu & Kashmir' },
    { code: '02', name: 'Himachal Pradesh' },
    { code: '03', name: 'Punjab' },
    { code: '04', name: 'Chandigarh' },
    { code: '05', name: 'Uttarakhand' },
    { code: '06', name: 'Haryana' },
    { code: '07', name: 'Delhi' },
    { code: '08', name: 'Rajasthan' },
    { code: '09', name: 'Uttar Pradesh' },
    { code: '10', name: 'Bihar' },
    { code: '11', name: 'Sikkim' },
    { code: '12', name: 'Arunachal Pradesh' },
    { code: '13', name: 'Nagaland' },
    { code: '14', name: 'Manipur' },
    { code: '15', name: 'Mizoram' },
    { code: '16', name: 'Tripura' },
    { code: '17', name: 'Meghalaya' },
    { code: '18', name: 'Assam' },
    { code: '19', name: 'West Bengal' },
    { code: '20', name: 'Jharkhand' },
    { code: '21', name: 'Odisha' },
    { code: '22', name: 'Chhattisgarh' },
    { code: '23', name: 'Madhya Pradesh' },
    { code: '24', name: 'Gujarat' },
    { code: '27', name: 'Maharashtra' },
    { code: '29', name: 'Karnataka' },
    { code: '30', name: 'Goa' },
    { code: '32', name: 'Kerala' },
    { code: '33', name: 'Tamil Nadu' },
    { code: '36', name: 'Telangana' },
    { code: '37', name: 'Andhra Pradesh' },
] as const;

// ─── Ledger / Voucher / Notes ─────────────────────────────────────────────────

export interface LedgerGroup {
    id: string;
    name: string;
    nature: 'asset' | 'liability' | 'income' | 'expense';
    parentId: string | null;
    isSystem: boolean;
}

/** A person on a shared family account (bills go to the account; the person is the patient). */
export interface FamilyMember {
    id: string;
    name: string;
    relationship?: string;
    gender?: string;
    age?: number | null;
    phone?: string;
    /** This person owns the account the others bill under. */
    isAccountHolder?: boolean;
}

export interface Ledger {
    id: string;
    name: string;
    groupId: string;
    groupName: string;
    nature: 'asset' | 'liability' | 'income' | 'expense';
    openingBalance: number;
    balanceType: 'Dr' | 'Cr';
    currentBalance: number;
    phone?: string;
    gstin?: string;
    address?: string;
    linkedCustomerId?: string;
    /** A shared family ledger: the people who bill to it (one picker row each). */
    isFamilyAccount?: boolean;
    familyMembers?: FamilyMember[];
    linkedDistributorId?: string;
    isSystem: boolean;
    createdAt: string;
    // Contact
    station?: string;
    mailTo?: string;
    contactPerson?: string;
    designation?: string;
    phoneOffice?: string;
    phoneResidence?: string;
    faxNo?: string;
    website?: string;
    email?: string;
    pincode?: string;
    // Compliance
    freezeUpto?: string | null;
    dlNo?: string;
    dlExpiry?: string | null;
    vatNo?: string;
    vatExpiry?: string | null;
    stNo?: string;
    stExpiry?: string | null;
    foodLicenceNo?: string;
    foodLicenceExpiry?: string | null;
    extraHeadingNo?: string;
    extraHeadingExpiry?: string | null;
    panNo?: string;
    itPanNo?: string;
    // GST / Tax
    gstHeading?: 'local' | 'central' | 'exempt';
    billExport?: 'gstn' | 'non_gstn';
    ledgerType?: 'registered' | 'unregistered' | 'composition' | 'consumer';
    // Settings
    balancingMethod?: 'bill_by_bill' | 'on_account';
    ledgerCategory?: string;
    state?: string;
    stateCode?: string;
    country?: string;
    color?: 'normal' | 'red' | 'green' | 'blue';
    isHidden?: boolean;
    retailioId?: string;
}

export interface PendingBill {
    id: string;
    invoiceNo: string;
    date: string;
    grandTotal: number;
    outstanding: number;
    invoiceType: 'sale' | 'purchase';
}

export interface BillAdjustment {
    invoiceId: string;
    invoiceType: 'sale' | 'purchase';
    adjustedAmount: number;
}

export interface VoucherLine {
    id?: string;
    ledgerId: string;
    ledgerName?: string;
    debit: number;
    credit: number;
    description?: string;
}

export interface Voucher {
    id: string;
    voucherType: 'receipt' | 'payment' | 'contra' | 'journal';
    voucherNo: string;
    date: string;
    narration?: string;
    totalAmount: number;
    paymentMode: 'cash' | 'bank' | 'upi';
    lines: VoucherLine[];
    createdBy: string;
    createdAt: string;
}

export interface DebitNoteItem {
    id?: string;
    batchId: string;
    productName: string;
    qty: number;
    rate: number;
    gstRate: number;
    total: number;
}

export interface DebitNote {
    id: string;
    debitNoteNo: string;
    date: string;
    distributorId: string;
    distributorName: string;
    purchaseInvoiceId?: string;
    reason: string;
    subtotal: number;
    gstAmount: number;
    totalAmount: number;
    status: 'pending' | 'adjusted' | 'refunded';
    items: DebitNoteItem[];
    createdAt: string;
    updatedAt: string;
}

export interface CreditNoteItem {
    id?: string;
    batchId: string;
    productName: string;
    qty: number;
    rate: number;
    gstRate: number;
    total: number;
}

export interface CreditNote {
    id: string;
    creditNoteNo: string;
    date: string;
    customerId?: string;
    customerName?: string;
    saleInvoiceId?: string;
    reason: string;
    subtotal: number;
    gstAmount: number;
    totalAmount: number;
    status: 'pending' | 'adjusted' | 'refunded';
    items: CreditNoteItem[];
    createdAt: string;
}

export interface LedgerStatement {
    ledger: Ledger;
    openingBalance: number;
    closingBalance: number;
    balanceType?: 'Cr' | 'Dr' | string;
    isCreditNature?: boolean;
    totalDebit?: number;
    totalCredit?: number;
    pageDebit?: number;
    pageCredit?: number;
    /** totals of the entries a search matched (all pages); the whole statement's totals are totalDebit / totalCredit */
    filteredDebit?: number;
    filteredCredit?: number;
    /** every entry in the date range, whatever the search */
    totalEntries?: number;
    pagination?: {
        page: number;
        page_size: number;
        total_count: number;
        total_pages: number;
        has_more: boolean;
    };
    transactions: LedgerTransaction[];
}

export interface LedgerTransaction {
    date: string;
    voucherNo: string;
    voucherType: string;
    description: string;
    debit: number;
    credit: number;
    balance: number;
    sourceType: string;  // 'PURCHASE' | 'SALE' | 'VOUCHER' | 'RETURN' | 'CREDIT_PAYMENT' | ...
    sourceId: string;    // UUID of the source document
    journalEntryId?: string;
}
