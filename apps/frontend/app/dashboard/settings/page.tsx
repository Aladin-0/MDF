'use client';

import { Suspense, useState, useCallback, useEffect } from 'react';
import { useSearchParams } from 'next/navigation';
import { usePermissions } from '@/hooks/usePermissions';
import { SettingsSidebar, type SectionId } from '@/components/settings/SettingsSidebar';
import { OutletSettingsSection } from '@/components/settings/OutletSettingsSection';
import { GSTSettingsSection } from '@/components/settings/GSTSettingsSection';
import { PrinterSettingsSection } from '@/components/settings/PrinterSettingsSection';
import { BillingSettingsSection } from '@/components/settings/BillingSettingsSection';
import { BillingPricingSettingsSection } from '@/components/settings/BillingPricingSettingsSection';
import { PurchaseOrderSettingsSection } from '@/components/settings/PurchaseOrderSettingsSection';
import { AttendanceSettingsSection } from '@/components/settings/AttendanceSettingsSection';
import { NotificationsSection } from '@/components/settings/NotificationsSection';
import { PreferencesSection } from '@/components/settings/PreferencesSection';
import { DataManagementSection } from '@/components/settings/DataManagementSection';
import { MargImportSection } from '@/components/settings/MargImportSection';
import { Button } from '@/components/ui/button';
import { useSettingsStore } from '@/store/settingsStore';

const SECTION_IDS: SectionId[] = [
    'outlet', 'gst', 'printer', 'billing', 'pricing', 'purchasing', 'attendance',
    'notifications', 'preferences', 'data', 'import',
];

function SettingsPageContent() {
    const { hasPermission } = usePermissions();
    const canManageSettings = hasPermission('manage_settings');
    const canImportMarg = hasPermission('import_marg_data');
    const searchParams = useSearchParams();

    const [activeSection, setActiveSection] = useState<SectionId>(
        canManageSettings ? 'outlet' : 'preferences'
    );

    // Deep link / keyboard shortcut: /dashboard/settings?tab=gst opens that section.
    const requestedTab = searchParams.get('tab');
    useEffect(() => {
        if (canManageSettings && requestedTab && (SECTION_IDS as string[]).includes(requestedTab)
            && (requestedTab !== 'import' || canImportMarg)) {
            setActiveSection(requestedTab as SectionId);
        }
    }, [requestedTab, canManageSettings, canImportMarg]);
    const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false);
    const [discardKey, setDiscardKey] = useState(0);

    const handleDirty = useCallback(() => setHasUnsavedChanges(true), []);
    const handleSaved = useCallback(() => setHasUnsavedChanges(false), []);

    function handleDiscard() {
        setDiscardKey((k) => k + 1);
        setHasUnsavedChanges(false);
    }


    const sectionProps = {
        onDirty: handleDirty,
        onSaved: handleSaved,
        discardKey,
    };

    const hasHydrated = useSettingsStore(s => s._hasHydrated);
    if (!hasHydrated) return null;

    // billing_staff / view_only: only preferences
    if (!canManageSettings) {
        return (
            <div className="max-w-2xl mx-auto">
                <div className="mb-6">
                    <h1 className="text-2xl font-bold text-slate-900">Settings</h1>
                    <p className="text-muted-foreground text-sm mt-1">App preferences</p>
                </div>
                <PreferencesSection {...sectionProps} />
            </div>
        );
    }

    return (
        <div className="relative">
            {/* Keyboard hint */}
            <div className="flex items-center justify-between gap-3 mb-4">
                <div className="min-w-0">
                    <h1 className="text-2xl font-bold text-slate-900">Settings</h1>
                    <p className="text-muted-foreground text-sm mt-1">
                        Pharmacy profile, printer setup, and preferences
                    </p>
                </div>
                <p className="hidden lg:block text-xs text-slate-400 font-mono bg-slate-100 px-3 py-1.5 rounded-lg">
                    Alt+G, O, … Jump to a section · Alt+/ All shortcuts
                </p>
            </div>

            {/* Two-column layout */}
            <div className="flex flex-col md:flex-row gap-0 md:min-h-[calc(100vh-10rem)] rounded-xl border bg-white overflow-hidden">
                {/* Left sidebar */}
                <SettingsSidebar
                    active={activeSection}
                    onChange={(id) => {
                        setActiveSection(id);
                    }}
                    hasUnsavedChanges={hasUnsavedChanges}
                    hidden={canImportMarg ? [] : ['import']}
                />

                {/* Right content panel */}
                <div className="flex-1 w-full min-w-0 p-4 sm:p-8 overflow-y-auto max-w-3xl pb-24 sm:pb-24">
                    {activeSection === 'outlet' && (
                        <OutletSettingsSection {...sectionProps} />
                    )}
                    {activeSection === 'gst' && (
                        <GSTSettingsSection {...sectionProps} />
                    )}
                    {activeSection === 'printer' && (
                        <PrinterSettingsSection {...sectionProps} />
                    )}
                    {activeSection === 'billing' && (
                        <BillingSettingsSection {...sectionProps} />
                    )}
                    {activeSection === 'pricing' && (
                        <BillingPricingSettingsSection />
                    )}
                    {activeSection === 'purchasing' && (
                        <PurchaseOrderSettingsSection />
                    )}
                    {activeSection === 'attendance' && (
                        <AttendanceSettingsSection {...sectionProps} />
                    )}
                    {activeSection === 'notifications' && (
                        <NotificationsSection {...sectionProps} />
                    )}
                    {activeSection === 'preferences' && (
                        <PreferencesSection {...sectionProps} />
                    )}
                    {activeSection === 'data' && (
                        <DataManagementSection />
                    )}
                    {activeSection === 'import' && canImportMarg && (
                        <MargImportSection />
                    )}
                </div>
            </div>

            {/* Unsaved changes banner */}
            {hasUnsavedChanges && (
                <div className="fixed bottom-0 left-0 right-0 z-50 bg-amber-50 border-t border-amber-200 px-4 sm:px-8 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex items-center gap-2">
                        <span className="text-amber-500 text-sm">●</span>
                        <p className="text-sm font-medium text-amber-800">
                            You have unsaved changes
                        </p>
                    </div>
                    <div className="flex gap-2 justify-end">
                        <Button variant="ghost" size="sm" onClick={handleDiscard}>
                            Discard
                        </Button>
                        <Button
                            size="sm"
                            onClick={() => {
                                // Click the active section's submit button
                                const submitBtn = document.querySelector<HTMLButtonElement>(
                                    'form button[type="submit"]'
                                );
                                if (submitBtn) {
                                    submitBtn.click();
                                } else {
                                    setHasUnsavedChanges(false);
                                }
                            }}
                        >
                            Save Changes
                        </Button>
                    </div>
                </div>
            )}
        </div>
    );
}

export default function SettingsPage() {
    // useSearchParams() must sit under a Suspense boundary in the Next.js app router.
    return (
        <Suspense fallback={null}>
            <SettingsPageContent />
        </Suspense>
    );
}
