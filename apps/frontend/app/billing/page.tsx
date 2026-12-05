'use client';

import { BillingHeaderStrip } from '@/components/billing/BillingHeaderStrip';
import { MainInvoiceWorkspace } from '@/components/billing/MainInvoiceWorkspace';
import { BottomCheckoutBar } from '@/components/billing/BottomCheckoutBar';
import { CustomerHistoryRail } from '@/components/billing/CustomerHistoryRail';
import { ActiveBillsTabs } from '@/components/billing/ActiveBillsTabs';
import { GlobalNavigation } from '@/components/layout/GlobalNavigation';
import { useBillingStore } from '@/store/billingStore';
import { useShallow } from 'zustand/react/shallow';
import { StaffPinEntry } from '@/components/billing/StaffPinEntry';
import { useAutosaveDraft } from '@/hooks/useAutosaveDraft';
import { useLoadDrafts } from '@/hooks/useLoadDrafts';
import { useSyncBillingSettings } from '@/hooks/useSyncBillingSettings';
import { BillSuccessScreen } from '@/components/billing/BillSuccessScreen';
import { InvoicePreviewModal } from '@/components/billing/InvoicePreviewModal';
import { useState, useEffect, Suspense, useRef } from 'react';
import { EditSaleHydrator } from '@/components/billing/EditSaleHydrator';
import { useEnterNavigation } from '@/hooks/useEnterNavigation';
import { useIsPhone } from '@/hooks/useIsPhone';
import { MobileBilling } from '@/components/billing/mobile/MobileBilling';
import { SuccessView } from '@/components/billing/mobile/SuccessView';
import { CalculatorWidget } from '@/components/ui/Calculator';
import { useShortcutHandler } from '@/hooks/useShortcutHandler';

export default function FullScreenBillingPage() {
    const { isPinVerified, activeDraftId, lastInvoice, setLastInvoice, drafts, createDraft, switchDraft } = useBillingStore(useShallow((s) => ({ isPinVerified: s.isPinVerified, activeDraftId: s.activeDraftId, lastInvoice: s.lastInvoice, setLastInvoice: s.setLastInvoice, drafts: s.drafts, createDraft: s.createDraft, switchDraft: s.switchDraft })));
    const hasHydrated = useBillingStore(state => state._hasHydrated);
    useAutosaveDraft();
    useSyncBillingSettings();
    const draftsLoaded = useLoadDrafts();
    const [showInvoicePreview, setShowInvoicePreview] = useState(false);
    const [calcOpen, setCalcOpen] = useState(false);
    useShortcutHandler('billing.calculator', () => setCalcOpen((v) => !v));
    useEffect(() => {
        const onToggle = () => setCalcOpen((v) => !v);
        window.addEventListener('mediflow:calculator', onToggle);
        return () => window.removeEventListener('mediflow:calculator', onToggle);
    }, []);
    const toggleMarginInfo = useBillingStore(s => s.toggleMarginInfo);
    // Phones (< 768px) get their own layout (components/billing/mobile); tablet and desktop keep the screen below, unchanged.
    // null until the browser has been asked: shown as the same "Loading" state, so nobody sees the wrong layout flash.
    const isPhone = useIsPhone();

    // There is always one bill on screen. Saving a bill closes the draft it was made from; when that was the only one nothing was left to draw:
    // the desktop layout recreated it (ActiveBillsTabs), the phone layout did not, so "New bill" after a save showed a blank page. Done here, once,
    // for both layouts and for every way of getting into this state (New bill, closing the last bill, a bill saved from another tab).
    useEffect(() => {
        if (!hasHydrated || !draftsLoaded) return;
        if (activeDraftId && drafts[activeDraftId]) return;
        const first = Object.keys(drafts)[0];
        if (first) switchDraft(first); else createDraft();
    }, [hasHydrated, draftsLoaded, activeDraftId, drafts, createDraft, switchDraft]);

    // Clear lastInvoice when leaving the billing page so returning never shows an old "Bill saved" screen
    useEffect(() => {
        return () => {
            useBillingStore.getState().setLastInvoice(null);
        };
    }, []);

    // Ensure billing store finishes rehydration on mount
    useEffect(() => {
        if (!useBillingStore.getState()._hasHydrated) {
            useBillingStore.persist?.rehydrate?.();
            useBillingStore.getState().setHasHydrated(true);
        }
    }, []);

    // Refs for enter navigation
    const customerRef = useRef<HTMLInputElement>(null);
    const doctorRef = useRef<HTMLInputElement>(null);
    const searchRef = useRef<HTMLInputElement>(null);
    const pageRef = useRef<HTMLDivElement>(null);
    useEnterNavigation([customerRef, doctorRef, searchRef]);

    // Strict Header-First Initial Focus (only on initial load or explicit tab switch)
    const lastSessionRef = useRef<string | null>(null);
    useEffect(() => {
        if (!hasHydrated || !draftsLoaded || !activeDraftId) return;
        const currentSession = drafts[activeDraftId]?.localSessionId || activeDraftId;
        
        // Prevent re-focusing if the draft ID simply mutated (e.g. autosaved from local- to server-uuid)
        if (lastSessionRef.current === currentSession) return;
        lastSessionRef.current = currentSession;

        // If the user is already interacting with an input (e.g. medicine search), do NOT yank focus away!
        if (document.activeElement && ['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
            return;
        }
        
        // Timeout to allow DOM refs to attach
        const timer = setTimeout(() => {
            if (customerRef.current) {
                // customerRef is now bound directly to the input, not a wrapper div
                customerRef.current.focus();
            }
        }, 50);

        return () => clearTimeout(timer);
    }, [hasHydrated, draftsLoaded, activeDraftId, drafts]);

    // Global Keyboard Shortcuts
    useEffect(() => {
        const handleGlobalKeyDown = (e: KeyboardEvent) => {
            // Prevent toggle if user is typing in an input, textarea, or select
            const target = e.target as HTMLElement;
            const activeEl = document.activeElement as HTMLElement;
            const isTyping = (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) ||
                             (activeEl && ['INPUT', 'TEXTAREA', 'SELECT'].includes(activeEl.tagName));
            if (isTyping) {
                return;
            }

            // Ctrl+Shift+M or Ctrl+M to toggle margin view
            if (e.ctrlKey && e.key.toLowerCase() === 'm') {
                e.preventDefault();
                toggleMarginInfo();
            }
        };
        window.addEventListener('keydown', handleGlobalKeyDown);
        return () => window.removeEventListener('keydown', handleGlobalKeyDown);
    }, [toggleMarginInfo]);

    if (!hasHydrated || !draftsLoaded || isPhone === null) {
        return (
            <div className="flex h-full w-full items-center justify-center bg-slate-100 text-slate-500 font-medium">
                Loading drafts...
            </div>
        );
    }

    if (!isPinVerified) {
        return (
            <div className="flex h-full w-full items-center justify-center bg-slate-100">
                <StaffPinEntry />
            </div>
        );
    }

    // /billing?edit=<id> (Modify on a bill): go straight to the editor. The previous bill's "Bill saved" screen must not come first:
    // while it shows, the editor (and the loader that fills it with the bill) is not on the page at all. The loader clears it itself.
    // Safe to read here: the page only gets this far after the client-side "Loading drafts" state, so there is no server markup to differ from.
    const isEditLink = typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('edit');

    if (isPhone && lastInvoice && !showInvoicePreview && !isEditLink) {
        return (
            <SuccessView
                invoice={lastInvoice}
                onNewBill={() => setLastInvoice(null)}
                onPrint={() => setShowInvoicePreview(true)}
                onViewInvoice={() => setShowInvoicePreview(true)}
            />
        );
    }

    if (lastInvoice && !showInvoicePreview && !isEditLink) {
        return (
            <div className="flex h-screen w-screen items-center justify-center bg-slate-50">
                <BillSuccessScreen
                    invoice={lastInvoice}
                    onNewBill={() => setLastInvoice(null)}
                    onPrint={() => {
                        setShowInvoicePreview(true);
                    }}
                    onViewInvoice={() => {
                        setShowInvoicePreview(true);
                    }}
                />
            </div>
        );
    }

    if (isPhone) {
        return (
            <>
                <Suspense fallback={null}>
                    <EditSaleHydrator />
                </Suspense>
                <MobileBilling key={`mobile-${(activeDraftId && drafts[activeDraftId]?.localSessionId) || activeDraftId}`} />
                <InvoicePreviewModal
                    isOpen={showInvoicePreview}
                    onClose={() => setShowInvoicePreview(false)}
                    invoice={lastInvoice as any}
                    onNewBill={() => setLastInvoice(null)}
                />
                {calcOpen && <CalculatorWidget onClose={() => setCalcOpen(false)} />}
            </>
        );
    }

    return (
        <div ref={pageRef} className="h-[100dvh] w-screen overflow-hidden flex flex-col bg-[#F8FAFC] font-sans">
            <Suspense fallback={null}>
                <EditSaleHydrator />
            </Suspense>
            {/* Global Top Navigation */}
            <div className="sticky top-0 z-50 w-full flex flex-col shrink-0">
                <GlobalNavigation />
            </div>
            {/* Unified Active Drafts & Session Strip */}
            <ActiveBillsTabs />

            {/* Main Workspace (Split Left/Right) */}
            {(() => {
                const activeDraft = activeDraftId ? drafts[activeDraftId] : null;
                const sessionKey = activeDraft?.localSessionId || activeDraftId;
                return (
                    <div className="flex flex-col lg:flex-row flex-1 min-h-0 overflow-hidden">
                        {/* Left Area: Context, Workspace & Docked Bottom Checkout */}
                        <div className="flex-1 w-full flex flex-col min-w-0 min-h-0">
                            {/* V3 Header Strip (Context Band) */}
                            {activeDraftId && <BillingHeaderStrip key={`header-${sessionKey}`} customerRef={customerRef} doctorRef={doctorRef} medicineSearchRef={searchRef} />}
                            
                            {/* Invoice Table Workspace */}
                            {activeDraftId && <MainInvoiceWorkspace key={`workspace-${sessionKey}`} searchRef={searchRef} />}

                            {/* Docked Bottom Checkout & Amount Breakdown */}
                            {activeDraftId && <BottomCheckoutBar key={`checkout-${sessionKey}`} />}
                        </div>

                        {/* Right Area: Customer Order History */}
                        <div className="hidden lg:block lg:w-[360px] xl:w-[420px] 2xl:w-[440px] shrink-0 min-h-0">
                            {activeDraftId && <CustomerHistoryRail key={`history-${sessionKey}`} />}
                        </div>
                    </div>
                );
            })()}
            
            <InvoicePreviewModal
                isOpen={showInvoicePreview}
                onClose={() => setShowInvoicePreview(false)}
                invoice={lastInvoice as any}
                onNewBill={() => setLastInvoice(null)}
            />
            {calcOpen && <CalculatorWidget onClose={() => setCalcOpen(false)} />}
        </div>
    );
}
