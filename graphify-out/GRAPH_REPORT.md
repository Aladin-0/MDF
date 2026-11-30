# Graph Report - mediflow-deployement  (2026-11-30)

## Corpus Check
- 1366 files · ~912,110 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 24 file(s) not represented in the graph (top: (none) 14, .Dockerfile 2, .xml 2)

## Summary
- 10604 nodes · 35609 edges · 385 communities (217 shown, 168 thin omitted)
- Extraction: 89% EXTRACTED · 11% INFERRED · 0% AMBIGUOUS · INFERRED: 4038 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `679f9bb4`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- poApi.ts
- DistributorsTab.tsx
- A.10 gst (`gst/urls.py`, prefix `/api/v1/gst/`; ALL use DRF `IsAuthenticated`, outlet = `request.user.outlet`; `reports/gst_urls.py` also mounted at the same prefix: periods/, summary/, reconciliation/, export/... belong to the reports fragment)
- ExpiryManagerPage.test.tsx
- margImport.ts
- purchases/views.py
- MasterProduct
- Button
- PaymentView.tsx
- PurchaseInvoice
- chain_views.py
- .process_outlet_xml
- purge
- PinTests
- billing/tests/conftest.py
- apiClient.ts
- dashboard/layout.tsx
- test_ocr_matching.py
- frontend/package.json
- read_answers
- 11.4 inventory / purchases — detail
- BatchTrace.test.tsx
- MasterProductFactory
- ErpReportService
- gemini_ocr.py
- rules.py
- 5.2 billing
- formatCurrency
- search_query.py
- package.json
- .data
- expiry.py
- SandboxGstProvider
- log_activity
- sale_update_service.py
- check_outlet_access
- .put
- ExporterPreflightValidator
- Batch
- LoginTests
- _str
- .stock
- pins.py
- frontend/types/index.ts
- GlobalNavigation.tsx
- BatchGrid.tsx
- Outlet model
- steps
- report.py
- usePurchaseEntry.ts
- get_audit_context
- Audit / activity tracking: review of the feature
- GST Phase 4B Integration Blueprint
- MasterProductFactory
- app/layout.tsx
- access.ts
- effective_permissions
- StockTable.test.tsx
- ProductEditTests
- parse_skips.js
- AuditContextMiddleware
- Backend requirements.txt
- expiry/page.tsx
- get_latest_log
- SaleEditMigrationTests
- BillingPage
- SelectContent
- dashboard_services.py
- FakePoBackend
- Batch model
- MediFlow API Reference
- BaseGstProvider
- MediFlow Stage-by-Stage Changelog
- os
- test_marg_import_screen.py
- einvoice.py
- @testing-library/user-event
- po_views.py
- MobilePurchase.test.tsx
- form.tsx
- ImmutabilityTests
- compilerOptions
- make_staff
- zod
- bill
- reports/urls.py
- IsSuperAdmin
- AddToShortbook.test.tsx
- MasterProductAlias
- OCRFlowTest
- line_amounts_before_bill_discount
- Batch
- expiryManager.ts
- sale_update_service.py
- django_db
- .put
- margImport.ts
- test-setup.ts
- read_quantity
- PurchaseLineSheet.test.tsx
- run_job
- VoucherBillAdjustmentSerializer
- test_valuation_summary.py
- @playwright/test
- ExpiryFilterBar.test.tsx
- test_customer_update.py
- Choices
- shortcuts.ts
- components.json
- PurchaseLineSheet.tsx
- SaleInvoice
- ledger_health.py
- .post
- Inventory page, stock list and stock adjustment
- ProductPage.test.tsx
- DefinitionApiTests
- scripts
- clean_edits
- usePurchaseProductSearch.ts
- GlobalModalManager.tsx
- Staff
- access.ts
- billingTotalsConsistency.test.ts
- Command
- billing/page.tsx
- .claude/CLAUDE.md
- gstRates.ts
- ScheduleReportTab.tsx
- test_orientation.py
- sales-bill-mod.spec.ts
- re
- DiffEngine
- ungz
- AddNewProductDrawer.test.tsx
- EditProductModal.tsx
- api.py
- redis
- MediFlow Invariant Matrix
- MediFlow Testing Architecture
- Billing POS Screen
- 5.4 reports
- 1.1 Run, build, test
- MiddlewareTests
- Purchase orders: the closed loop
- audit.ts
- billingMarginUtils.ts
- calculate_line_item
- 11.1 Highest-priority items (cross-cutting summary)
- AddNewProductDrawer.test.tsx
- core/permissions.py
- staffPermissions.ts
- 3. Screens
- ActivityTab
- Batch-wise tracking: how other software does it, where MediFlow stands, and how to get the best of both
- test_marg_import_screen.py
- ActivityLogAdmin
- manifest.json
- ApiHelper
- billingMarginUtils.ts
- postgres
- MediFlow Backend Developer Documentation v2.0
- SaleInvoice model
- GSTDashboard component tree
- WebcamCapture
- Ledger
- test_gst_end_to_end.py
- @testing-library/user-event
- useOutletId
- clean_units.py
- 0028_grant_correction_subrights_to_existing_editors.py
- AuditContextPermission
- SettingsTab
- OutletFilteredManager
- build_plan
- GlobalShortcuts.tsx
- StaffPinAuthTests
- RevisionsRegressionTest
- TestSaleModificationOptionsView
- training_data.py
- BatchPlan
- Outlet
- signals.py
- billing/views.py
- frontend
- volumes
- GSTTransactionSnapshot model (apps/reports/models.py)
- repair_stock_ledger.py
- TestCase
- FailureLimiter
- AuditPage.test.tsx
- 0004_outlet_state_code.py
- TestBatchSchema
- OutletFilteredManager
- LoginPage
- CustomerCreateUpdateSerializer
- inventory/views.py
- backend
- TZ
- nginx
- PurchaseInvoice / PurchaseItem (GRN)
- gst_transaction_snapshot (append-only table)
- ActivityLogAdmin
- constants/index.ts
- SummaryTests
- PurchaseInvoiceAuditSerializer
- StaffManager
- shortcutCommands.ts
- SaleInvoiceAuditSerializer
- SalesReturnAuditSerializer
- Command
- QuotationListCreateView
- Calculator.tsx
- celery
- .clean
- settingsStore.outlet.test.ts
- ValueError
- DraftInvoiceSerializer
- Command
- shared_task
- .has_return
- payloadSchemas.ts
- AuditConfig
- TestCase
- .is_irn_cancelable
- line_insights
- InventoryConfig
- Any
- types/api.ts
- depends_on
- healthcheck
- SaleInvoice / SaleItem
- C.4 `lib/apiClient.ts` (2228 L) — the single typed API facade
- Command
- po_services.py
- Exception
- AuditContextPermission
- TestCase
- offline-db.ts
- accounts/views.py
- test-api.js
- xlsx_helpers.py
- build
- constants/package.json
- AlertsRow.tsx
- OutletFilteredManager
- request_gst_otp
- LoginPage
- .get
- .get
- NewPurchaseFormUX.test.tsx
- PartnerSerializer
- useBillingStore
- MediFlow (MDF) — Production Deployment Guide
- date
- AuditJWTAuthentication
- AccountsConfig
- RISKS / GAPS (report only)
- 1.1 Run, build, test
- .post
- OutletFilteredManager
- files.py
- types/package.json
- sync_contracts.sh
- OutletFilteredManager
- atomic
- SalesReturnAuditSerializer
- Exception
- 3. Design
- 0012_migrate_pack_sizes.py
- landing_rate_per_pack
- GlobalModalManager.tsx
- .eslintrc.json
- test-math.js
- RightBillingRail.tsx
- scan_cleanup.py
- billingStore.ts
- Command
- payloadSchemas.ts
- 0017_po_renumber_duplicates.py
- 0019_po_normalise_old_statuses.py
- line_cost_floor
- 0031_staff_pin_lookup.py
- PurchaseDetailModal.test.tsx
- BillingConfig
- PurchasesConfig
- dev-health-check.sh
- .as_user
- .patch
- AttendanceRecord
- AuditPage.test.tsx
- StockAdjustmentModal.test.tsx
- ScanRowStrip.tsx
- QuotationSaleSchemaParityTest
- PurchaseItemFormData
- Command
- 0009_append_only.py
- 0015_activate_pharma_tax_slabs.py
- 0012_migrate_pack_sizes.py
- 0016_staff_can_edit_purchase_returns_and_more.py
- 0017_staff_can_modify_paid_purchases_and_more.py
- 0031_staff_pin_lookup.py
- 0006_migrate_billrevisions.py
- CoreConfig
- Gap
- 0009_populate_opening_qty.py
- 0013_inventory_search_performance.py
- test_db_name.py

## God Nodes (most connected - your core abstractions)
1. `cn()` - 574 edges
2. `react` - 388 edges
3. `Button` - 366 edges
4. `Outlet` - 292 edges
5. `lucide-react` - 260 edges
6. `Batch` - 241 edges
7. `useOutletId()` - 200 edges
8. `SaleInvoice` - 187 edges
9. `Input` - 187 edges
10. `useAuthStore` - 163 edges

## Surprising Connections (you probably didn't know these)
- `A.6 accounts: dashboard (view classes exist in `accounts/views.py:2133-2155`, but ONLY referenced from the unmounted `accounts/urls.py`)` --references--> `IsManagerOrAbove`  [INFERRED]
  PROJECT_MAP.md → apps/backend/apps/core/permissions.py
- `C. Design` --references--> `CanViewAuditHistory`  [INFERRED]
  docs/AUDIT_FEATURE_REPORT.md → apps/backend/apps/core/permissions.py
- `What it does` --references--> `StockAdjustment`  [INFERRED]
  docs/EXPIRY.md → apps/backend/apps/inventory/models.py
- `F.4 Tests (backend)` --references--> `authenticated_client()`  [INFERRED]
  PROJECT_MAP.md → apps/backend/conftest.py
- `ScheduleHRegister (l.296) `billing_schedulehregister`` --references--> `schedule_h_validate()`  [INFERRED]
  PROJECT_MAP.md → apps/backend/apps/billing/services.py

## Import Cycles
- 2-file cycle: `apps/backend/apps/purchases/po_services.py -> apps/backend/apps/purchases/services.py -> apps/backend/apps/purchases/po_services.py`
- 3-file cycle: `apps/backend/apps/audit/policy.py -> apps/backend/apps/audit/recorder.py -> apps/backend/apps/audit/rules.py -> apps/backend/apps/audit/policy.py`

## Hyperedges (group relationships)
- **Atomic purchase/payment flow updating stock and ledger** — docs_backend_documentation_purchase_save_logic, docs_backend_documentation_bill_by_bill_payment, docs_backend_documentation_ledgerentry, docs_backend_documentation_batch_model, docs_backend_documentation_critical_rules [EXTRACTED 1.00]
- **GST Dashboard UI component and API flow** — docs_plans_gst_dashboard_b2_plan_gstdashboard, docs_plans_gst_dashboard_b2_plan_validation_panel, docs_plans_gst_dashboard_b2_plan_reconciliation_widget, docs_plans_gst_dashboard_b2_plan_gst_api_contracts, docs_plans_gst_dashboard_b2_plan_export_actions [EXTRACTED 1.00]
- **GST snapshot population from Sale, SalesReturn and Purchase items** — docs_phase2_snapshot_mapping_rules_saleitem_mapping, docs_phase2_snapshot_mapping_rules_salesreturnitem_mapping, docs_phase2_snapshot_mapping_rules_purchaseitem_mapping, docs_phase2_snapshot_mapping_rules_gst_transaction_snapshot [EXTRACTED 1.00]

## Communities (385 total, 168 thin omitted)

### Community 0 - "poApi.ts"
Cohesion: 0.07
Nodes (27): CanAccessPurchases, CanCancelPurchaseOrders, CanCreatePurchases, CanSendPurchaseOrders, _outlet_id(), PublicPORateThrottle, PublicPurchaseOrderView, PurchaseOrderBulkCreateView (+19 more)

### Community 1 - "DistributorsTab.tsx"
Cohesion: 0.04
Nodes (133): LoginForm(), LoginPage(), metadata, OverviewPage(), DocumentRevision, RevisionDetailPage(), REFUND_MODE_LABELS, SaleReturnsPage() (+125 more)

### Community 2 - "A.10 gst (`gst/urls.py`, prefix `/api/v1/gst/`; ALL use DRF `IsAuthenticated`, outlet = `request.user.outlet`; `reports/gst_urls.py` also mounted at the same prefix: periods/, summary/, reconciliation/, export/... belong to the reports fragment)"
Cohesion: 0.14
Nodes (9): LogoutView, get_user_outlet(), is_sandbox_allowed(), mask_gstin(), mask_username(), 4.1 accounts / attendance / audit / core / gst, A.10 gst (`gst/urls.py`, prefix `/api/v1/gst/`; ALL use DRF `IsAuthenticated`, outlet = `request.user.outlet`; `reports/gst_urls.py` also mounted at the same prefix: periods/, summary/, reconciliation/, export/... belong to the reports fragment), A.1 accounts: auth (`accounts/auth_urls.py`, prefix `/api/v1/auth/`) (+1 more)

### Community 3 - "ExpiryManagerPage.test.tsx"
Cohesion: 0.11
Nodes (12): mockToast, renderPage(), ROWS, table(), tick(), mockToast, getSearch(), listeners (+4 more)

### Community 4 - "margImport.ts"
Cohesion: 0.06
Nodes (63): DifferenceRows(), DifferencesPanel(), FieldChoice(), SizeChanges(), USE_LABELS, MargImportSection(), check(), download() (+55 more)

### Community 5 - "purchases/views.py"
Cohesion: 0.03
Nodes (42): Doctor, Meta, DocumentRevisionV2, Meta, Command, is_bug_shift(), _parse(), true_date_from_steps() (+34 more)

### Community 6 - "MasterProduct"
Cohesion: 0.02
Nodes (86): analyze(), analyze(), preview_excel(), Command, first_supplier(), Command, Command, Command (+78 more)

### Community 7 - "Button"
Cohesion: 0.03
Nodes (164): INR(), LEDGER_SORT_OPTIONS, LedgerStatementPage(), handleRowClick(), SourceType, txColor(), txIcon(), txTypeLabel() (+156 more)

### Community 8 - "PaymentView.tsx"
Cohesion: 0.08
Nodes (27): CheckoutFlags, CheckRow, CollectState, CollectStateInput, countLossLines(), FixTarget, formatINR(), getCheckRows() (+19 more)

### Community 9 - "PurchaseInvoice"
Cohesion: 0.03
Nodes (41): _posted_purchases(), PaymentAllocation, Meta, PaymentEntry, Meta, parse_purchase_pkg(), landing_includes_gst(), return_rates() (+33 more)

### Community 10 - "chain_views.py"
Cohesion: 0.05
Nodes (38): Command, get_audit_context(), _actor(), after_commit(), _go(), client_ip(), _count_failure(), device_label() (+30 more)

### Community 12 - "purge"
Cohesion: 0.08
Nodes (9): Command, Command, AuditPolicy, Meta, _allow_purge(), maybe_purge(), purge(), allow_history_rewrite() (+1 more)

### Community 14 - "billing/tests/conftest.py"
Cohesion: 0.14
Nodes (9): batch_a(), batch_b(), batch_c(), default_outlet(), product_a_pack10(), product_b_inclusive(), product_c_low_stock(), registered_customer() (+1 more)

### Community 15 - "apiClient.ts"
Cohesion: 0.05
Nodes (52): columnHelper, GSTR1Page(), InvoiceRow, GSTR2APage(), GSTR2AWarningRow, col31, col4, GSTR3BPage() (+44 more)

### Community 16 - "dashboard/layout.tsx"
Cohesion: 0.41
Nodes (10): AdminLayout(), BillingLayout(), DashboardLayout(), DashboardLayout(), DashboardSkeleton(), SKELETON_HEIGHTS, GlobalOverlays(), OfflineBanner() (+2 more)

### Community 17 - "test_ocr_matching.py"
Cohesion: 0.05
Nodes (57): build_product_matcher(), match(), _catalog_index(), _distributor_records(), learn_distributor_alias(), is_own_name(), _product_context(), _product_payload() (+49 more)

### Community 18 - "frontend/package.json"
Cohesion: 0.04
Nodes (77): dependencies, class-variance-authority@^0.7.1, clsx@^2.1.1, cmdk@^1.1.1, date-fns@^4.1.0, dexie@^4.3.0, fuse.js@^7.5.0, @hookform/resolvers@^5.2.2 (+69 more)

### Community 19 - "read_answers"
Cohesion: 0.21
Nodes (5): Command, batch_key(), _number(), read_answers(), take()

### Community 20 - "11.4 inventory / purchases — detail"
Cohesion: 0.13
Nodes (9): POError, _fail(), _get_outlet(), _get_po(), po_errors(), wrapper(), PurchaseOrderSettingsView, serialize_detail() (+1 more)

### Community 21 - "BatchTrace.test.tsx"
Cohesion: 0.33
Nodes (3): PACK, setup(), trace

### Community 22 - "MasterProductFactory"
Cohesion: 0.20
Nodes (4): EditBatchModal(), batch, mockToast, open()

### Community 23 - "ErpReportService"
Cohesion: 0.05
Nodes (37): devDependencies, autoprefixer@10.4.19, eslint@8.57.0, eslint-config-next@14.2.15, identity-obj-proxy@^3.0.0, jest@^30.3.0, jest-environment-jsdom@^30.3.0, openapi-typescript@^7.13.0 (+29 more)

### Community 24 - "gemini_ocr.py"
Cohesion: 0.04
Nodes (78): fetch_sandbox_access_token(), build_prompt(), _cache(), call_gemini(), check_line_math(), check_row_alignment(), _clean_box(), extract_invoice() (+70 more)

### Community 25 - "rules.py"
Cohesion: 0.14
Nodes (28): _rules_view(), ActivityEvent, Meta, rule_setting(), _cfg(), _count_today(), dry_run(), evaluate_event() (+20 more)

### Community 26 - "5.2 billing"
Cohesion: 0.10
Nodes (21): batch_no(), 5.2 billing, BillRevision (l.786) `billing_billrevision`, CreditAccount (l.326) `billing_creditaccount`, CreditTransaction (l.370) `billing_credittransaction`, DraftInvoice (l.846) `billing_draftinvoice`, DraftInvoiceItem (l.893) `billing_draftinvoiceitem`, ExpenseEntry (l.632) `billing_expenseentry` (+13 more)

### Community 27 - "formatCurrency"
Cohesion: 0.02
Nodes (230): ProductInventoryPage(), batch(), getDetail, inDays(), mockAllowed, mockRouter, mockToast, product() (+222 more)

### Community 28 - "search_query.py"
Cohesion: 0.19
Nodes (21): item(), line(), load(), marg_files(), run_phase2(), sheet_of(), test_a_real_load_refuses_a_live_outlet_and_unanswered_lists(), test_another_outlet_is_never_touched() (+13 more)

### Community 29 - "package.json"
Cohesion: 0.06
Nodes (38): author, bugs, url, dependencies, @radix-ui/react-alert-dialog@^1.1.15, description, devDependencies, @testing-library/react@^16.3.2 (+30 more)

### Community 30 - ".data"
Cohesion: 0.12
Nodes (9): AccessTests, at(), DashboardBase, MarginTests, SalesTotalsTests, TopSellerTests, TrendTests, _get_requested_outlet_id() (+1 more)

### Community 31 - "expiry.py"
Cohesion: 0.07
Nodes (28): build_rows(), confirms_identity(), _count(), _date(), expiry_queryset(), ExpiryFilters, ExpiryParamError, _money() (+20 more)

### Community 32 - "SandboxGstProvider"
Cohesion: 0.19
Nodes (4): Command, SandboxGstProvider, SandboxAuthError, TaxpayerAuthError

### Community 33 - "log_activity"
Cohesion: 0.05
Nodes (8): AuditContextMiddleware, ActivityLogSerializer, Meta, log_activity(), AuditLogTests, dummy_get_response(), AsyncLoggingTests, BillingRevisionTests

### Community 34 - "sale_update_service.py"
Cohesion: 0.02
Nodes (71): atomic_debit_note_update(), _recompute_invoice_outstanding(), _amounts_by_rate(), _build_purchase_gst_lines(), _build_sale_gst_lines(), _cess_ledger(), _create_lines_and_update_balances(), _get_components_safe() (+63 more)

### Community 35 - "check_outlet_access"
Cohesion: 0.06
Nodes (22): CanEditPurchaseInvoice, CanEditSaleReturns, CanEditSalesInvoice, CanManagePartners, CanManageProducts, CanViewAuditHistory, CanViewBillRevisionHistory, CanViewPurchaseRates (+14 more)

### Community 36 - ".put"
Cohesion: 0.12
Nodes (7): inventory_cache_version(), BatchEditBase, FreshnessTests, PermissionTests, StockSafetyTests, ValidationTests, WarningTests

### Community 37 - "ExporterPreflightValidator"
Cohesion: 0.08
Nodes (9): safe_pos(), get_col_letter(), ExporterPreflightValidator, GSTR1ValidationConfig, GSTR1Validator, GSTR3BPreflightValidator, check_decimals(), is_zero() (+1 more)

### Community 38 - "Batch"
Cohesion: 0.02
Nodes (105): LedgerFactory, Meta, LedgerGroupFactory, Meta, OutletFactory, Meta, StaffFactory, Meta (+97 more)

### Community 40 - "_str"
Cohesion: 0.09
Nodes (12): _build_pack_lookup(), _clean_salt(), _date(), _dec(), _gstin(), _hsn(), _int(), _marg_drug_type() (+4 more)

### Community 41 - ".stock"
Cohesion: 0.19
Nodes (5): AccessControlBase, AdjustmentTests, ExpiryTests, InventoryListBase, LowStockTests

### Community 42 - "pins.py"
Cohesion: 0.09
Nodes (18): hashed_pin_fields(), _mac(), make_receipt(), pin_blocked_response(), pin_matches(), set_pin(), _slow_check(), staff_with_pin() (+10 more)

### Community 43 - "frontend/types/index.ts"
Cohesion: 0.03
Nodes (99): BillAdjustmentModalProps, Props, PaymentMixCardProps, LeaderboardStaff, StatCardsRowProps, INVOICE_PAPERS, Props, ExportButton() (+91 more)

### Community 44 - "GlobalNavigation.tsx"
Cohesion: 0.05
Nodes (26): _calculate_confidence(), _deskew(), detect_column_map(), extract_text_blocks(), match_distributor(), OCRProviderError, _outlet_identity(), parse_footer() (+18 more)

### Community 45 - "BatchGrid.tsx"
Cohesion: 0.08
Nodes (50): BatchGrid(), BatchGridProps, COLUMNS, ColumnSpec, GridBatchRow, optionsFor(), selectValue(), SHOW_AS_MONEY (+42 more)

### Community 46 - "Outlet model"
Cohesion: 0.13
Nodes (24): distributorsApi, Marg Data Import guide, Manavata Pharma outlet, SAI Medical outlet, Accounting invariants (double-entry zero-sum), MediFlow Model Fields Reference, DebitNote model, DebitNoteItem model (+16 more)

### Community 47 - "steps"
Cohesion: 0.07
Nodes (28): BASE_URL, CI, jobs, test, name, on, pull_request, push (+20 more)

### Community 48 - "report.py"
Cohesion: 0.09
Nodes (19): annotated_batches(), _book(), classify(), classify_batch(), _describe(), packs(), repair(), Result (+11 more)

### Community 49 - "usePurchaseEntry.ts"
Cohesion: 0.07
Nodes (37): BillDiscountShortfall(), EditSaleHydrator(), get, replace, isTextEntry(), SummaryBarProps, useKeyboardOpen(), money() (+29 more)

### Community 50 - "get_audit_context"
Cohesion: 0.25
Nodes (4): AuditContext, get_audit_context(), reset_audit_context(), set_audit_context()

### Community 51 - "Audit / activity tracking: review of the feature"
Cohesion: 0.14
Nodes (13): 1. The short version, 3. Findings, 4. What works well, 5. What I could not check, 6. Decisions I need from you, 7. Suggested plan, 8. Evidence (re-run any time), A. Events are not being recorded (+5 more)

### Community 52 - "GST Phase 4B Integration Blueprint"
Cohesion: 0.24
Nodes (11): GST Phase 4B Integration Blueprint, GSTR2BFetchService (planned), GSTR2BReconciliationService (planned), GstReconciliationMatch model (planned), IMS (Invoice Management System) Phase 4C, GSTR-2B reconciliation precedes IMS and filing, GST Sandbox Deferred Plan, Kept sandbox foundation (models and services) (+3 more)

### Community 53 - "MasterProductFactory"
Cohesion: 0.08
Nodes (32): CustomerFactory, Meta, test_sale_create_api(), test_sale_create_flat_discount_reconciliation_with_smart_capping(), test_sale_create_invalid_payload(), test_sale_create_prevents_loss_sale_below_ptr(), test_sale_create_prevents_loss_sale_when_base_item_under_cost(), test_sale_create_pure_free_quantity_scheme_item() (+24 more)

### Community 54 - "app/layout.tsx"
Cohesion: 0.15
Nodes (15): metadata, RootLayout(), viewport, ErrorBoundary, Props, State, Toast, ToastActionElement (+7 more)

### Community 55 - "access.ts"
Cohesion: 0.18
Nodes (3): ScanPhotoCleanupTest, _ScanTestBase, StaleDraftCleanupTest

### Community 56 - "effective_permissions"
Cohesion: 0.10
Nodes (7): EffectivePermissionsMatchTheApi, PermissionMatrixFixtureTests, Command, build_permission_matrix(), _User, canonical_role(), effective_permissions()

### Community 57 - "StockTable.test.tsx"
Cohesion: 0.21
Nodes (6): batch(), getStock, inDays(), mockToast, product(), renderTable()

### Community 59 - "parse_skips.js"
Cohesion: 0.20
Nodes (8): allFiles, files, fs, glob, jsFiles, path, skipList, testDir

### Community 61 - "Backend requirements.txt"
Cohesion: 0.18
Nodes (11): Backend requirements.txt, Celery + Redis task queue, cryptography (Fernet), Django 5.0.3, Django REST Framework + SimpleJWT, OCR stack (rapidocr-onnxruntime, opencv, rapidfuzz, google-genai, pydantic), PostgreSQL driver psycopg2-binary, WeasyPrint / ReportLab PDF generation (+3 more)

### Community 62 - "expiry/page.tsx"
Cohesion: 0.11
Nodes (14): card(), entry(), healthMock, ledgerMock, mockListeners, mockRouter, mockToast, PACK (+6 more)

### Community 63 - "get_latest_log"
Cohesion: 0.06
Nodes (10): count_logs(), _events(), get_latest_log(), LegacyLog, make_batch(), make_product(), AuthEventTests, ChangesDiffTests (+2 more)

### Community 66 - "SelectContent"
Cohesion: 0.02
Nodes (162): ExpensesPage(), PayablesPage(), ReceivablesPage(), INR(), STATUS_BADGE, TYPE_COLORS, VoucherListPage(), getInvoiceStatus() (+154 more)

### Community 67 - "dashboard_services.py"
Cohesion: 0.16
Nodes (10): _f(), gross_margin(), hourly_sales(), outstanding_credit(), period_totals(), previous_range(), sales_queryset(), staff_leaderboard() (+2 more)

### Community 69 - "Batch model"
Cohesion: 0.23
Nodes (12): openpyxl / xlrd / django-import-export, productsApi, import_marg_data management command, Batch model, CreditNoteItem model, MasterProduct model, SaleItem model, SalesReturn model (+4 more)

### Community 70 - "MediFlow API Reference"
Cohesion: 0.23
Nodes (12): Batch expiry status (ACTIVE / NEAR_EXPIRY / EXPIRED), MediFlow API Reference, authApi, dashboardApi, inventoryApi, Mock API layer (lib/mockApi.ts, NEXT_PUBLIC_USE_MOCK), Mock data IDs reference (staff, products, distributors, purchases), purchasesApi (+4 more)

### Community 72 - "MediFlow Stage-by-Stage Changelog"
Cohesion: 0.12
Nodes (22): MediFlow Stage-by-Stage Changelog, billingStore (Zustand), lib/gst.ts GST calculation helper, lib/offline-db.ts Dexie IndexedDB, Stage 1 Project Scaffold and Auth, Stage 2 Dashboard Layout and Navigation, Stage 3 KPI Dashboard and Charts, Stage 4 Billing POS (+14 more)

### Community 73 - "os"
Cohesion: 0.14
Nodes (6): SandboxAPIClient, SandboxIntegrationError, cancel_einvoice(), get_irn_by_document_details(), fetch_eway_bill_pdf(), A.11 integrations / compliance / apps/apps/gst (no HTTP routes)

### Community 74 - "test_marg_import_screen.py"
Cohesion: 0.17
Nodes (10): DISTRIBUTORS, LABEL, Line, ME, PO, PRODUCTS, SB, SB_LABEL (+2 more)

### Community 75 - "einvoice.py"
Cohesion: 0.29
Nodes (4): line_hsn(), generate_irn_payload(), _quantize(), request_einvoice()

### Community 76 - "@testing-library/user-event"
Cohesion: 0.14
Nodes (11): row(), assign, DIST, setup(), GROUPS, ROWS, setup(), remove (+3 more)

### Community 77 - "po_views.py"
Cohesion: 0.05
Nodes (78): InvoiceSkeleton(), PastInvoicePage(), QuotationsPage(), SECTION_IDS, SettingsPage(), SettingsPageContent(), SmartCheckInBanner(), InvoicePreviewModal() (+70 more)

### Community 78 - "MobilePurchase.test.tsx"
Cohesion: 0.20
Nodes (6): handleSave(), createPurchase, mockToast, phone(), updatePurchase, state()

### Community 79 - "form.tsx"
Cohesion: 0.16
Nodes (13): FormControl, FormDescription, FormFieldContext, FormFieldContextValue, FormItem, FormItemContext, FormItemContextValue, FormMessage (+5 more)

### Community 81 - "compilerOptions"
Cohesion: 0.10
Nodes (19): compilerOptions, allowJs, baseUrl, esModuleInterop, incremental, isolatedModules, jsx, lib (+11 more)

### Community 82 - "make_staff"
Cohesion: 0.06
Nodes (5): make_outlet(), make_staff(), AuditAPITests, IsSuperAdminPermissionTests, UserTimelineTests

### Community 83 - "zod"
Cohesion: 0.07
Nodes (21): ManualAttendanceFormValues, manualAttendanceSchema, LoginFormValues, loginSchema, ScheduleHData, scheduleHSchema, CreditPaymentFormData, creditPaymentSchema (+13 more)

### Community 84 - "bill"
Cohesion: 0.29
Nodes (5): bill(), stock(), test_a_discount_that_really_goes_below_cost_is_refused_in_plain_words_and_nothing_is_sold(), test_a_total_that_simply_does_not_match_its_lines_is_still_blocked(), test_it_also_saves_once_the_batch_carries_its_real_landing_cost()

### Community 85 - "reports/urls.py"
Cohesion: 0.08
Nodes (8): BaseErpReportView, ConsolidatedSalesBookExportView, ConsolidatedSalesBookView, GrossLossOnReturnView, GrossProfitReportView, PurchaseReturnBookExportView, PurchaseReturnBookView, SalesReturnBookView

### Community 87 - "AddToShortbook.test.tsx"
Cohesion: 0.28
Nodes (7): api(), calls, DISTS, INFO(), mockToast, openPopup(), wrap()

### Community 88 - "MasterProductAlias"
Cohesion: 0.03
Nodes (114): LEDGER_NAME_COLORS, LedgersPage(), handleLedgerSaved(), handleSync(), load(), NATURE_COLORS, STATUS_COLORS, EditSaleReturnPage() (+106 more)

### Community 89 - "OCRFlowTest"
Cohesion: 0.09
Nodes (8): default_storage_exists(), _fake_call(), _gemini_payload(), _jpeg(), MultiPageScanTest, OCRFlowTest, ReviewFindingsTest, TrainingDataTest

### Community 90 - "line_amounts_before_bill_discount"
Cohesion: 0.39
Nodes (3): line_amounts_before_bill_discount(), _price_from_rate(), _to_decimal()

### Community 91 - "Batch"
Cohesion: 0.18
Nodes (21): QuotationItem, Meta, QuotationItemSerializer, Meta, convert(), post(), quote(), saved() (+13 more)

### Community 92 - "expiryManager.ts"
Cohesion: 0.03
Nodes (198): ExpiryManagerPage(), ExpiryManagerView(), StockLedgerPage(), StockLedgerView(), AssignSupplierDialog(), Props, chip(), DistributorOption (+190 more)

### Community 93 - "sale_update_service.py"
Cohesion: 0.03
Nodes (41): DocumentRevisionV2LegacyAdapterSerializer, Meta, QuotationConvertView, SaleItemSerializer, Meta, CreateSalesReturnView, CreditAccountDetailView, CreditAccountListView (+33 more)

### Community 94 - "django_db"
Cohesion: 0.01
Nodes (160): Migration, Migration, Migration, Migration, Migration, Migration, Migration, Migration (+152 more)

### Community 95 - ".put"
Cohesion: 0.08
Nodes (34): formatLedgerBalance(), getBalBadgeColor(), LedgerPicker(), MobilePurchase(), MobilePurchaseProps, PurchaseBanners(), CREDIT_DAYS, PurchaseDetailsSheet() (+26 more)

### Community 98 - "read_quantity"
Cohesion: 0.29
Nodes (4): Quantity, read_quantity(), test_an_ambiguous_part_quantity_is_never_guessed(), test_marg_prints_packs_dot_loose()

### Community 99 - "PurchaseLineSheet.test.tsx"
Cohesion: 0.19
Nodes (4): BillRevisionPermissionTests, MockView, has_bill_revision_permission(), HasBillRevisionPermission

### Community 100 - "run_job"
Cohesion: 0.29
Nodes (3): busy_key(), run_job(), marg_import_task()

### Community 101 - "VoucherBillAdjustmentSerializer"
Cohesion: 0.29
Nodes (4): VoucherBillAdjustmentSerializer, Meta, VoucherLineSerializer, Meta

### Community 102 - "test_valuation_summary.py"
Cohesion: 0.22
Nodes (3): FreshnessTests, SummaryTests, ValuationBase

### Community 103 - "@playwright/test"
Cohesion: 0.12
Nodes (4): RevisionHistoryPage, { test, expect }, { test, expect }, @playwright/test

### Community 106 - "test_customer_update.py"
Cohesion: 0.21
Nodes (17): ledger_of(), shop(), person(), put(), test_a_customer_imported_with_a_landline_number_can_still_be_edited(), test_a_family_members_edit_leaves_the_owners_ledger_and_limit_alone(), test_a_ledger_name_another_ledger_already_uses_does_not_fail_the_save(), test_a_ledger_name_typed_by_hand_in_accounts_is_left_alone() (+9 more)

### Community 108 - "shortcuts.ts"
Cohesion: 0.08
Nodes (21): ACCOUNTS_SHORTCUTS, BILL_JUMPS, BILLING_SHORTCUTS, BROWSER_RESERVED, create(), CREATE_SHORTCUTS, GENERAL_SHORTCUTS, go() (+13 more)

### Community 109 - "components.json"
Cohesion: 0.13
Nodes (14): aliases, components, utils, iconLibrary, rsc, $schema, style, tailwind (+6 more)

### Community 110 - "PurchaseLineSheet.tsx"
Cohesion: 0.19
Nodes (20): fmtAmt(), dmy(), Kv(), Letterhead, money(), PURCHASE_PAPER_WIDTH_PX, PurchaseInvoiceDocument(), expiryShort() (+12 more)

### Community 111 - "SaleInvoice"
Cohesion: 0.02
Nodes (136): customer_for_ledger(), AgingLimitExceededException, CreditLimitExceededException, validate_credit_exposure(), validate_invoice_aging(), validate_statutory_compliance(), _in_days(), returns_total() (+128 more)

### Community 112 - "ledger_health.py"
Cohesion: 0.15
Nodes (36): BAR, Fig(), PurchaseLineCard(), PurchaseLineSheet(), cellInputCls(), formatStockQty(), ItemFieldError, normName() (+28 more)

### Community 115 - "ProductPage.test.tsx"
Cohesion: 0.11
Nodes (13): AttendanceRecord, Meta, AttendanceCheckInView, AttendanceCheckOutView, AttendanceMonthlyView, AttendanceMyIpView, AttendanceSummaryView, AttendanceTodayView (+5 more)

### Community 117 - "scripts"
Cohesion: 0.14
Nodes (14): scripts, build, dev, lint, start, sync-api, test, test:e2e (+6 more)

### Community 118 - "clean_edits"
Cohesion: 0.40
Nodes (3): clean_choices(), clean_edits(), _num()

### Community 120 - "GlobalModalManager.tsx"
Cohesion: 0.11
Nodes (12): AllOutletsView, OrganizationDetailView, OrganizationOutletListView, own_organization_or_404(), Frontend pieces, How to add or change a permission, Known limits (decisions, not bugs), Roles (the only five that exist) (+4 more)

### Community 121 - "Staff"
Cohesion: 0.02
Nodes (32): Staff, Meta, OrganizationFactory, Meta, StaffPinAuthTests, ActivityLog, Meta, DocumentRevision (+24 more)

### Community 122 - "access.ts"
Cohesion: 0.11
Nodes (22): ADMIN_ROLES, BILLING_ROLES, canonicalRole(), fallbackPermissions(), hasAllPermissions(), hasAnyPermission(), hasPermission(), isKnownRole() (+14 more)

### Community 123 - "billingTotalsConsistency.test.ts"
Cohesion: 0.05
Nodes (76): InlineRowEditor(), InlineRowEditorProps, MainInvoiceWorkspace(), MainInvoiceWorkspaceProps, AddLineBody(), AddLineSheetProps, batchStockWording(), describeInBill() (+68 more)

### Community 125 - "billing/page.tsx"
Cohesion: 0.07
Nodes (26): FullScreenBillingPage(), ActiveBillsTabs(), BillSuccessScreen(), BillSuccessScreenProps, SuccessView(), invoice, setup(), toast (+18 more)

### Community 128 - "ScheduleReportTab.tsx"
Cohesion: 0.23
Nodes (14): need(), RevisionNotAllowed, body(), create(), quantity_only_staff(), scope(), test_a_nonsense_rupee_figure_is_ignored(), test_a_percent_discount_remembers_no_rupees() (+6 more)

### Community 129 - "test_orientation.py"
Cohesion: 0.10
Nodes (21): auto_rotate_enabled(), prepare_image(), snap_row_boxes(), verify_model(), _box_dims(), detect_orientation(), _engine(), locate_rows() (+13 more)

### Community 130 - "sales-bill-mod.spec.ts"
Cohesion: 0.14
Nodes (5): nextConfig, path, withSerwist, manifest, root

### Community 131 - "re"
Cohesion: 0.13
Nodes (27): PackSizeConfirmDialogProps, useOpenPOs(), usePurchaseEntry(), useCheckDuplicateInvoice(), useConfirmDraft(), useCreatePurchase(), useUpdatePurchase(), useStableCallback() (+19 more)

### Community 134 - "AddNewProductDrawer.test.tsx"
Cohesion: 0.03
Nodes (45): batch(), original, product(), setup(), sub, subOther, renderList(), Harness() (+37 more)

### Community 135 - "EditProductModal.tsx"
Cohesion: 0.05
Nodes (71): AttendancePage(), AdjustTarget, count, InventoryPage(), InventoryView(), StaffPage(), SmartCheckInAction(), BatchBreakdownProps (+63 more)

### Community 137 - "api.py"
Cohesion: 0.08
Nodes (33): _actor_names(), apply_filters(), _d(), EditLogView, entity_ref(), _err(), event_json(), EventDetailView (+25 more)

### Community 138 - "redis"
Cohesion: 0.17
Nodes (11): driver, networks, internal, command, container_name, image, networks, restart (+3 more)

### Community 139 - "MediFlow Invariant Matrix"
Cohesion: 0.18
Nodes (12): MediFlow Business Flow Matrix, BF-001 Create Sale Bill, BF-002 Edit Sale Bill, Playwright E2E testing strategy, Purchase workflow matrix (create, edit/revision, return), MediFlow Invariant Matrix, API integrity invariants (select_for_update, atomic, tenant isolation), GST calculation invariants (intra/inter-state split, rounding) (+4 more)

### Community 141 - "MediFlow Testing Architecture"
Cohesion: 0.17
Nodes (12): Mock Data Scenarios (Clean, Warnings, Blocked), Inventory Management Module, Permission System (usePermissions, PermissionGate), MediFlow Testing Architecture, Decimal Precision and Ledger Math Testing, E-Way Bill / Sandbox NIC Compliance Testing, GST Snapshot Sync Timezone Testing (gst_snapshot_service), InventoryValuationView testing (+4 more)

### Community 142 - "Billing POS Screen"
Cohesion: 0.17
Nodes (12): authStore (Zustand), Billing POS Screen, billingStore (Zustand), GST Backward Calculation (lib/gst.ts), Invoice Print System (A4 and Thermal), apiClient mock/real API toggle (NEXT_PUBLIC_USE_MOCK), Mock Data Catalogue, Offline Bill Queue (Dexie MediFlowDB) (+4 more)

### Community 143 - "5.4 reports"
Cohesion: 0.03
Nodes (130): AccountsLayout(), NAV_LINKS, DetailRow(), StatCard(), MetricData, MetricWidget(), REPORT_DIRECTORY, ReportCategory (+122 more)

### Community 145 - "1.1 Run, build, test"
Cohesion: 0.24
Nodes (5): Command, tally(), _figures(), _same(), _Undo

### Community 146 - "MiddlewareTests"
Cohesion: 0.07
Nodes (23): _clean_item(), _clean_name(), extract_line_items(), _group_into_rows(), _normalise_date(), _ocr_cell_number(), parse_header(), _validate_item_math() (+15 more)

### Community 147 - "Purchase orders: the closed loop"
Cohesion: 0.20
Nodes (5): q2(), D(), ResolveItemAmountsTests, SplitAmountsTests, resolve_item_amounts()

### Community 148 - "audit.ts"
Cohesion: 0.09
Nodes (59): AuditPage(), Tab, TABS, ActivityTab(), exportNow(), Labeled(), AttentionTab(), FlagCard() (+51 more)

### Community 149 - "billingMarginUtils.ts"
Cohesion: 0.24
Nodes (5): _invoice(), _note(), PurchaseBookServiceTests, PurchaseReturnBookServiceTests, _qs()

### Community 151 - "calculate_line_item"
Cohesion: 0.18
Nodes (5): _is_consolidated(), _purchase_less_returns(), PurchaseBookExportView, PurchaseBookView, PurchaseReportRouteTests

### Community 152 - "11.1 Highest-priority items (cross-cutting summary)"
Cohesion: 0.06
Nodes (18): BillRevision, Meta, SalesView, MethodPermissionMixin, PaymentListCreateView, PurchasesView, DistributorPaymentView, Users, roles and permissions (+10 more)

### Community 153 - "AddNewProductDrawer.test.tsx"
Cohesion: 0.08
Nodes (12): BankDepositView, DailyCashReportView, DailySnapshotExportView, DailySnapshotView, make_cache_key(), split_gst(), 9.4 Reports logic map, A.1 `/api/v1/reports/...` (R/urls.py) (+4 more)

### Community 155 - "staffPermissions.ts"
Cohesion: 0.15
Nodes (18): ASSIGNABLE_ROLES, AssignableRole, buildStaffPayload(), customisedFlags(), defaultFormValues(), FLAG_FANOUT, FLAG_SOURCES, FlagValues (+10 more)

### Community 157 - "3. Screens"
Cohesion: 0.14
Nodes (14): 5.3 inventory & purchases, 5.4 reports, 5. Data models, B1. inventory/models.py, B2. purchases/models.py, DailyCashReport (models.py:207, table `reports_dailycashreport`), DeferredITCEntry (models.py:134, table `reports_deferreditcentry`), FixedMonthlyExpense (models.py:176, table `reports_fixedmonthlyexpense`) (+6 more)

### Community 159 - "Batch-wise tracking: how other software does it, where MediFlow stands, and how to get the best of both"
Cohesion: 0.09
Nodes (22): 1. The short version, 2. What is wrong with the page in your screenshot, 2a. What you see (layout), 2b. What the data says (read-only queries on the dev database), 3. How other software handles batch tracking, 4. What they all share, 5. Scorecard, 6. Best of both: what to build, front to back (+14 more)

### Community 160 - "test_marg_import_screen.py"
Cohesion: 0.08
Nodes (40): MargMigrationView, StockLedgerAdmin, MargImportRun, Meta, apply(), catalogue(), choose(), daybook_xml() (+32 more)

### Community 162 - "manifest.json"
Cohesion: 0.20
Nodes (9): background_color, description, display, icons, name, orientation, short_name, start_url (+1 more)

### Community 164 - "billingMarginUtils.ts"
Cohesion: 0.06
Nodes (50): handleSave(), handleSave(), handleClear(), handleKey(), handleSave(), lineUpdatesFromTotals(), blank, get (+42 more)

### Community 165 - "postgres"
Cohesion: 0.20
Nodes (10): POSTGRES_DB, POSTGRES_PASSWORD, POSTGRES_USER, container_name, environment, image, networks, restart (+2 more)

### Community 166 - "MediFlow Backend Developer Documentation v2.0"
Cohesion: 0.24
Nodes (10): MediFlow Backend Developer Documentation v2.0, REST API Specification (/api/v1), JWT Authentication (Simple JWT), Critical Backend Rules (atomicity, outlet filter, no negative stock), Outlet-based Multi-Tenancy Model, MediFlow Project Report (Phase 1 Frontend), Tech Stack (Next.js 14, Django, PostgreSQL, Redis), Staff PIN Quick Reference Card (+2 more)

### Community 167 - "SaleInvoice model"
Cohesion: 0.29
Nodes (10): CreditAccount model, CreditNote model, CreditTransaction model, Customer model, Doctor model, NotificationLog model, ReceiptAllocation model, ReceiptEntry model (+2 more)

### Community 168 - "GSTDashboard component tree"
Cohesion: 0.27
Nodes (10): Phase B2 GST Dashboard UI MVP Design, GSTR-1/3B JSON and Reconciliation CSV Export, GST Dashboard API Contracts (periods, summary, reconciliation, export), GSTDashboard component tree, ReconciliationWidget and Deferred ITC, ValidationPanel and validation badge states, Date-Range Filtering and GSTR3BValidator period synthesis, GST Dashboard MVP README (+2 more)

### Community 169 - "WebcamCapture"
Cohesion: 0.27
Nodes (11): api_client(), _names(), setup_data(), test_discontinued_products_are_never_returned_even_by_fuzzy_match(), test_every_word_must_match_so_extra_words_narrow_the_results(), test_gibberish_does_not_surface_unrelated_products(), test_names_starting_with_the_query_rank_before_other_matches(), test_search_context_expiry() (+3 more)

### Community 170 - "Ledger"
Cohesion: 0.02
Nodes (93): account_people(), debtors_group(), FamilyAccountError, has_family(), _owns_money(), resolve_bill_parties(), Command, Command (+85 more)

### Community 171 - "test_gst_end_to_end.py"
Cohesion: 0.08
Nodes (41): bill(), line(), PurchaseReturnTest, bought_without_gstin(), credit_warnings(), give_back(), journal_total(), purchase() (+33 more)

### Community 173 - "useOutletId"
Cohesion: 0.02
Nodes (189): PurchaseOrderDetailPage(), PurchasesPage(), TAB_VALUES, tabs, fmt(), PublicPurchaseOrderPage(), STATUS_NOTE, AttendanceTodaySummary() (+181 more)

### Community 174 - "clean_units.py"
Cohesion: 0.60
Nodes (5): focusTarget(), orderedBillIds(), runShortcutCommand(), ShortcutCommandContext, stepBill()

### Community 177 - "SettingsTab"
Cohesion: 0.29
Nodes (3): CustomerAdmin, PostDatedChequeAdmin, StaffAdmin

### Community 179 - "build_plan"
Cohesion: 0.07
Nodes (27): build_plan(), _choose(), score(), _diff(), gst_text(), Issue, mrp_text(), _pack_of() (+19 more)

### Community 180 - "GlobalShortcuts.tsx"
Cohesion: 0.09
Nodes (39): consume(), GlobalShortcuts(), HELP_STEP, isModalOpen(), Kbd(), addToRemoveQueue(), dispatch(), genId() (+31 more)

### Community 183 - "TestSaleModificationOptionsView"
Cohesion: 0.18
Nodes (6): on_outlet_created(), ReportsConfig, connect(), _deleted(), _drop(), _saved()

### Community 184 - "training_data.py"
Cohesion: 0.08
Nodes (16): MasterProductAlias, Meta, Command, ScanTrainingSample, Meta, ocr_raw_data(), ai_items(), compress_for_training() (+8 more)

### Community 186 - "Outlet"
Cohesion: 0.02
Nodes (116): Partner, Meta, AttendanceManualView, world(), ChainDashboardView, OrganizationListView, default_print_settings_retail(), default_print_settings_wholesale() (+108 more)

### Community 187 - "signals.py"
Cohesion: 0.29
Nodes (6): serwist, WorkerGlobalScope, serwist@^9.5.13, @serwist/next@^9.5.13, serwist, @serwist/next

### Community 189 - "frontend"
Cohesion: 0.22
Nodes (9): command, container_name, depends_on, env_file, networks, ports, restart, volumes (+1 more)

### Community 190 - "volumes"
Cohesion: 0.22
Nodes (9): external, name, external, name, volumes, media_files, postgres_data, redis_data (+1 more)

### Community 191 - "GSTTransactionSnapshot model (apps/reports/models.py)"
Cohesion: 0.25
Nodes (9): Phase 2 GST Snapshot Mapping Rules, Phase 2 GST Snapshot Source Map, Customer (accounts.Customer), Distributor (purchases.Distributor), GSTTransactionSnapshot model (apps/reports/models.py), Outlet (core.Outlet), PurchaseItem (purchases), SaleItem (billing) (+1 more)

### Community 193 - "repair_stock_ledger.py"
Cohesion: 0.24
Nodes (4): Migration, Migration, Migration, Migration

### Community 198 - "TestBatchSchema"
Cohesion: 0.13
Nodes (11): _canonical_pack_type(), fix_batch_pack_type(), Migration, TestBatchSchema, Keeping the two copies in step, Pack size, unit and type (and selling loose), PKG on a purchase line (units per pack), The model (+3 more)

### Community 201 - "LoginPage"
Cohesion: 0.19
Nodes (17): cleanNumber(), NumField(), NumFieldProps, Host(), Section(), TextField(), Field(), FieldContent() (+9 more)

### Community 203 - "inventory/views.py"
Cohesion: 0.02
Nodes (88): stock_alerts(), make_world(), test_40_percent_is_a_known_standard_rate(), test_a_40_percent_product_in_stock_can_be_sold(), test_an_impossible_rate_is_still_refused(), test_no_rate_is_refused_for_not_being_a_current_slab(), with_rate(), TaxSlab (+80 more)

### Community 204 - "backend"
Cohesion: 0.25
Nodes (8): command, container_name, env_file, networks, ports, restart, volumes, backend

### Community 205 - "TZ"
Cohesion: 0.29
Nodes (8): environment, environment, DJANGO_SETTINGS_MODULE, NODE_ENV, TZ, environment, environment, environment

### Community 206 - "nginx"
Cohesion: 0.25
Nodes (8): container_name, depends_on, image, networks, ports, restart, volumes, nginx

### Community 207 - "PurchaseInvoice / PurchaseItem (GRN)"
Cohesion: 0.36
Nodes (8): Accounts Tables (PaymentEntry, PaymentAllocation, ReceiptEntry, ExpenseEntry), Batch (inventory table), Bill-by-Bill Payment Allocation, Distributor model, FEFO Batch Selection on Sale, LedgerEntry (auto-generated running balance), Atomic Purchase Save Logic, PurchaseInvoice / PurchaseItem (GRN)

### Community 208 - "gst_transaction_snapshot (append-only table)"
Cohesion: 0.36
Nodes (8): Append-Only Snapshot Principle, Snapshot Exclusions: PurchaseReturn, Debit/Credit Notes, RCM, gst_transaction_snapshot (append-only table), IGST vs CGST/SGST Split Rule, Polarity Sign Convention (sale/return/purchase), PurchaseItem to Snapshot Mapping, SaleItem to Snapshot Mapping, SalesReturnItem to Snapshot Mapping

### Community 210 - "constants/index.ts"
Cohesion: 0.40
Nodes (4): createJestConfig, customJestConfig, ESM_ONLY_DEPENDENCIES, nextJest

### Community 211 - "SummaryTests"
Cohesion: 0.40
Nodes (3): axios@^1.13.6, axios, axios

### Community 214 - "shortcutCommands.ts"
Cohesion: 0.02
Nodes (59): calls, data, refetch, mockDoctors, abdul, mockCustomerQuery, DATA, family (+51 more)

### Community 216 - "SalesReturnAuditSerializer"
Cohesion: 0.50
Nodes (3): tailwindcss@3.4.1, config, tailwindcss

### Community 219 - "QuotationListCreateView"
Cohesion: 0.13
Nodes (8): convert_dict_to_camel_case(), snake_to_camel(), _fit_decimals(), QuotationDetailView, QuotationListCreateView, _retail_prices(), QuotationSerializer, Meta

### Community 223 - "Calculator.tsx"
Cohesion: 0.33
Nodes (6): BtnType, BUTTONS, CalcButton, CalculatorProps, CalculatorWidget(), safeEval()

### Community 224 - "celery"
Cohesion: 0.29
Nodes (7): command, container_name, env_file, networks, restart, volumes, celery

### Community 226 - "settingsStore.outlet.test.ts"
Cohesion: 0.33
Nodes (3): AgingBucket, CreditAging, TODAY

### Community 229 - "DraftInvoiceSerializer"
Cohesion: 0.12
Nodes (9): DraftInvoice, Meta, DraftInvoiceItem, Meta, DraftInvoiceItemSerializer, Meta, DraftInvoiceSerializer, Meta (+1 more)

### Community 231 - "Command"
Cohesion: 0.22
Nodes (10): show(), first(), Host(), search, EntryHarness(), goodLine(), makeEntry(), out (+2 more)

### Community 233 - ".has_return"
Cohesion: 0.33
Nodes (5): GST: the rules, Input tax credit needs a supplier GSTIN, Inter-state or intra-state: one rule, Known limits (not yet decided or built), What a document is worth

### Community 236 - "TestCase"
Cohesion: 0.13
Nodes (13): AuditJWTAuthentication, 4.4 reports (+ `/api/v1/gst/` routes owned by reports), 7.1 Backend / infra variables, 7.2 Frontend env & build config, 7.3 Django settings highlights, 7. Config and environment (names only — no secret values), D.1 Environment variables (names only), D.2 Config (+5 more)

### Community 237 - ".is_irn_cancelable"
Cohesion: 0.36
Nodes (3): calculate_line_item(), resolve_unit_rate(), TaxCalculatorService

### Community 238 - "line_insights"
Cohesion: 0.08
Nodes (18): POSequence, Meta, line_insights(), low_stock_candidates(), on_order_map(), on_order_qty(), shortbook_add(), suggest_distributor() (+10 more)

### Community 240 - "Any"
Cohesion: 0.25
Nodes (3): NotificationLog, Meta, send_whatsapp_reminder()

### Community 241 - "types/api.ts"
Cohesion: 0.33
Nodes (5): components, $defs, operations, paths, webhooks

### Community 242 - "depends_on"
Cohesion: 0.40
Nodes (6): depends_on, depends_on, postgres, redis, condition, condition

### Community 243 - "healthcheck"
Cohesion: 0.53
Nodes (6): interval, retries, test, timeout, healthcheck, healthcheck

### Community 244 - "SaleInvoice / SaleItem"
Cohesion: 0.33
Nodes (6): Customer model, Auto Invoice Numbering (INV-YYYY-NNNNNN), SaleInvoice / SaleItem, Schedule H Blocking Validation, ScheduleHRegister, Schedule H/H1/X/Narcotic Handling (ScheduleHModal)

### Community 245 - "C.4 `lib/apiClient.ts` (2228 L) — the single typed API facade"
Cohesion: 0.20
Nodes (9): customerBody(), API, Deployment, Editing a customer (what must stay true), Family accounts (shared mobile number + shared credit), Model, Retail only, Rules (enforced by the server, `apps/accounts/family_accounts.py`) (+1 more)

### Community 247 - "po_services.py"
Cohesion: 0.08
Nodes (30): POEvent, Meta, PurchaseOrderItem, Meta, ShortbookItem, Meta, _close(), create_po() (+22 more)

### Community 250 - "Exception"
Cohesion: 0.10
Nodes (32): Providers(), THEME_OPTION, SessionSync(), authApi, applyOutletContext(), switchOutlet(), queryClient, bumpSessionEpoch() (+24 more)

### Community 251 - "AuditContextPermission"
Cohesion: 0.22
Nodes (6): AuditContextPermission, GSTR3BValidationConfig, 5.1 accounts / attendance / audit / core, B.2 attendance (`attendance/models.py`), B.3 audit (`audit/models.py`), B.5 gst

### Community 252 - "TestCase"
Cohesion: 0.20
Nodes (9): Audit trail, Customers, families and shared credit, Deploying to production, Expiry Manager, graphify, Mobile layout, Pack size, unit and type, Project map (read first) (+1 more)

### Community 256 - "accounts/views.py"
Cohesion: 0.03
Nodes (42): DashboardService, _live_sales(), account_ledger(), attach_member(), create_family_account(), detach_member(), ensure_customer_ledger(), sync_customer_ledger() (+34 more)

### Community 258 - "test-api.js"
Cohesion: 0.40
Nodes (3): http, options, req

### Community 259 - "xlsx_helpers.py"
Cohesion: 0.07
Nodes (23): build_workbook(), build_workbook(), build_workbook(), packs_words(), _s(), signed_words(), Plan, accountant_rows() (+15 more)

### Community 260 - "build"
Cohesion: 0.60
Nodes (5): build, context, dockerfile, build, build

### Community 262 - "constants/package.json"
Cohesion: 0.40
Nodes (4): exports, main, name, version

### Community 263 - "AlertsRow.tsx"
Cohesion: 0.29
Nodes (10): AlertCard(), AlertCardProps, AlertCardSkeleton(), AlertItem, TONE, AlertsRow(), AlertsRowProps, expiryStatus() (+2 more)

### Community 267 - ".get"
Cohesion: 0.09
Nodes (14): _d(), filters_text(), describe(), pack_of(), resolve_sources(), row_json(), _split_reason(), summary_filters() (+6 more)

### Community 269 - ".get"
Cohesion: 0.12
Nodes (9): _date_or_none(), build_group_data(), ledger_closing(), classify_balance_sheet_group(), get_descendant_group_ids(), build_group_block(), group_total(), ledger_rows_for_group() (+1 more)

### Community 271 - "NewPurchaseFormUX.test.tsx"
Cohesion: 0.11
Nodes (18): NewPurchaseForm(), draftItem(), iso(), mockCreatePurchase, mockToast, renderForm(), restoreWith(), mockRowRenders (+10 more)

### Community 272 - "PartnerSerializer"
Cohesion: 0.14
Nodes (7): PartnerShareHistory, Meta, PartnerDetailView, PartnerListCreateView, PartnerSerializer, Meta, A.4 accounts: doctors, partners

### Community 273 - "useBillingStore"
Cohesion: 0.05
Nodes (71): AddLineSheet(), batch(), product(), setup(), setupWithCart(), BarcodeScanner(), BarcodeScannerProps, FORMATS (+63 more)

### Community 274 - "MediFlow (MDF) — Production Deployment Guide"
Cohesion: 0.10
Nodes (20): 1. Server layout (the facts that matter), 2. The server config is intentionally different from git — preserve it, 3. How to connect (no `sshpass` on the dev machine), 4. Deployment procedure (what was done on 2026-11-03), 4b. Extra pre-deploy checks for the access-control release (login + roles), 5. Things a future deploy should watch for, 6. Rollback, Docker volumes (hold ALL real data — never delete) (+12 more)

### Community 281 - "RISKS / GAPS (report only)"
Cohesion: 0.04
Nodes (27): AuditService, DebitNoteItemSerializer, Meta, DebitNoteSerializer, Meta, LedgerGroupSerializer, Meta, LedgerSerializer (+19 more)

### Community 284 - "1.1 Run, build, test"
Cohesion: 0.29
Nodes (7): 1.1 Run, build, test, F.1 Whole stack (Docker), F.2 Backend without Docker, F.3 Frontend, F.4 Tests (backend), F.5 CI (`.github/workflows/playwright.yml`, name "Playwright Tests"), F.6 Celery schedule

### Community 285 - ".post"
Cohesion: 0.13
Nodes (12): _same_organization(), user_can_access_outlet(), unpack(), _bad(), _busy(), _kept(), _mode(), _outlet() (+4 more)

### Community 289 - "files.py"
Cohesion: 0.09
Nodes (37): clean_xml(), company_key(), company_of(), _dec(), MargFileError, MargGroup, MargItem, MargItemLine (+29 more)

### Community 292 - "types/package.json"
Cohesion: 0.50
Nodes (3): main, name, version

### Community 298 - "Exception"
Cohesion: 0.10
Nodes (14): Command, PurchaseOrder, Meta, expire_overdue(), open_pos_for(), today(), allowed_actions(), _filtered() (+6 more)

### Community 301 - "3. Design"
Cohesion: 0.11
Nodes (17): flags(), 1. What the research says, 2. What you will get, 3.1 One store, one vocabulary, 3.2 What gets tracked (by risk), 3.3 Suspicious behaviour (explainable rules, no black box), 3.4 Screens, 3.5 Integrity and retention (+9 more)

### Community 306 - "landing_rate_per_pack"
Cohesion: 0.21
Nodes (6): _d(), effective_rate(), for_batch(), landing_from_purchase_item(), landing_rate_per_pack(), Command

### Community 307 - "GlobalModalManager.tsx"
Cohesion: 0.25
Nodes (12): AddOutletModal, BillAdjustmentModal, BulkReminderModal, CreateDoctorModal, CreateLedgerModal, GlobalModalManager(), ManualAttendanceModal, StaffFormModal (+4 more)

### Community 310 - "RightBillingRail.tsx"
Cohesion: 0.05
Nodes (38): RightBillingRail(), useCheckout(), useSaveBill(), calculateTotalMargin(), BY_NAME, codeFromGstin(), codeFromState(), isInterstate() (+30 more)

### Community 317 - "scan_cleanup.py"
Cohesion: 0.10
Nodes (10): Command, PurchaseInvoicePage, Meta, cleanup_scan_photos(), delete_stored_file(), draft_auto_delete_at(), draft_ttl_days(), ttl_hours() (+2 more)

### Community 318 - "billingStore.ts"
Cohesion: 0.06
Nodes (38): CreateDoctorModalProps, DoctorPickerProps, DoctorSearch(), DoctorSearchProps, TransactionStrip(), useLoadDrafts(), billCustomerFromLedger(), editedMember() (+30 more)

### Community 325 - "Command"
Cohesion: 0.36
Nodes (3): Command, _mask_gstin(), _mask_phone()

### Community 328 - "payloadSchemas.ts"
Cohesion: 0.18
Nodes (10): PurchasePayload, PurchasePayloadSchema, ReturnPayload, ReturnPayloadSchema, SalePayload, SalePayloadSchema, ScheduleHPayload, ScheduleHPayloadSchema (+2 more)

### Community 336 - "PurchaseDetailModal.test.tsx"
Cohesion: 0.25
Nodes (4): invoice(), item(), push, setup()

### Community 337 - "BillingConfig"
Cohesion: 0.31
Nodes (8): PermissionGateProps, ShortcutDef, Permission, canAccessPath(), matches(), requiredPermissionFor(), ROUTE_RULES, RouteRule

### Community 338 - "PurchasesConfig"
Cohesion: 0.33
Nodes (3): PostDatedCheque, Meta, process_pdc_bounced()

### Community 377 - ".as_user"
Cohesion: 0.07
Nodes (6): LegacyCustomRoleTests, make_staff(), MergedViewPermissionTests, OutletIsolationTests, UnprotectedWriteEndpointTests, SwitchOutletTests

### Community 417 - "AuditPage.test.tsx"
Cohesion: 0.14
Nodes (6): event, flag, m, perms, renderPage(), QUICK_EDIT_LABELS

### Community 420 - "StockAdjustmentModal.test.tsx"
Cohesion: 0.29
Nodes (4): bottle, mockToast, open(), strip

### Community 422 - "ScanRowStrip.tsx"
Cohesion: 0.52
Nodes (5): rowStripStyle(), ScanRowBox, ScanRowStrip(), STRIP_CONTEXT, stripWindow()

### Community 433 - "PurchaseItemFormData"
Cohesion: 0.14
Nodes (15): PurchaseLineCardProps, Props, applyGstAndFreightToBaseRate(), calculateBaseLandingRate(), calculatePurchaseItem(), calculatePurchaseTotals(), CheckFix, getPurchaseChecks() (+7 more)

## Knowledge Gaps
- **49 isolated node(s):** `DJANGO_SETTINGS_MODULE`, `next/core-web-vitals`, `BF-002 Edit Sale Bill`, `API integrity invariants (select_for_update, atomic, tenant isolation)`, `GST calculation invariants (intra/inter-state split, rounding)` (+44 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 3629 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **168 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Outlet` connect `Outlet` to `accounts/views.py`, `poApi.ts`, `purchases/views.py`, `MasterProduct`, `api.py`, `PurchaseInvoice`, `purge`, `PartnerSerializer`, `test_ocr_matching.py`, `1.1 Run, build, test`, `read_answers`, `11.4 inventory / purchases — detail`, `calculate_line_item`, `11.1 Highest-priority items (cross-cutting summary)`, `RISKS / GAPS (report only)`, `expiry.py`, `test_marg_import_screen.py`, `log_activity`, `sale_update_service.py`, `Batch`, `WebcamCapture`, `Ledger`, `test_gst_end_to_end.py`, `GlobalNavigation.tsx`, `0012_migrate_pack_sizes.py`, `report.py`, `TestSaleModificationOptionsView`, `access.ts`, `scan_cleanup.py`, `Command`, `TestBatchSchema`, `inventory/views.py`, `ActivityLogAdmin`, `make_staff`, `PurchaseInvoiceAuditSerializer`, `reports/urls.py`, `IsSuperAdmin`, `OCRFlowTest`, `QuotationListCreateView`, `sale_update_service.py`, `django_db`, `PurchaseLineSheet.test.tsx`, `SaleInvoice`, `ProductPage.test.tsx`, `GlobalModalManager.tsx`, `Staff`?**
  _High betweenness centrality (0.075) - this node is a cross-community bridge._
- **Are the 185 inferred relationships involving `Outlet` (e.g. with `Command` and `Command`) actually correct?**
  _`Outlet` has 185 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DJANGO_SETTINGS_MODULE`, `next/core-web-vitals`, `BF-002 Edit Sale Bill` to the rest of the system?**
  _49 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `poApi.ts` be split into smaller, more focused modules?**
  _Cohesion score 0.07474747474747474 - nodes in this community are weakly interconnected._
- **Why does `9.1 Module dependency overview` connect `SaleInvoice` to `accounts/views.py`, `test_marg_import_screen.py`, `sale_update_service.py`, `check_outlet_access`, `Batch`, `MasterProduct`, `frontend/types/index.ts`, `TestCase`, `Staff`, `Outlet`, `sale_update_service.py`?**
  _High betweenness centrality (0.071) - this node is a cross-community bridge._
- **Should `DistributorsTab.tsx` be split into smaller, more focused modules?**
  _Cohesion score 0.03840920983778127 - nodes in this community are weakly interconnected._
- **Why does `AuthUser` connect `frontend/types/index.ts` to `BillingConfig`, `access.ts`, `DistributorsTab.tsx`, `SaleInvoice`?**
  _High betweenness centrality (0.069) - this node is a cross-community bridge._