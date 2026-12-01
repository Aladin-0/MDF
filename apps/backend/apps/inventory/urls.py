from django.urls import path
from apps.inventory.views import (
    ProductSearchView, InventoryListView, InventoryAlertsView, InventoryAdjustView,
    ProductListView, ProductDetailView, ProductBatchesView, InventoryExportExcelView,
    BatchLandingCostView, StockLedgerView, StockLedgerBatchesView, BatchAvailabilityCheckView,
    BatchDetailUpdateView, OutletProductConfigView, MasterCatalogSearchView, ProductSubstitutesView, ProductSuggestionsView
)

from apps.inventory.ledger_views import AssignSupplierView, BatchTraceView, StockLedgerProductsView, StockLedgerHealthView
from apps.inventory.expiry_views import (
    ExpiryChallanDetailView, ExpiryChallanListCreateView, ExpiryExportView, ExpiryListView, ExpiryRemoveView,
)
from apps.inventory.marg_import_views import (
    MargImportAnswersView, MargImportApplyView, MargImportChoicesView, MargImportDifferencesView, MargImportFileView,
    MargImportRunView, MargImportView, MargStockChoicesView, MargStockRowsView,
)

urlpatterns = [
    path('batches/<uuid:batch_id>/', BatchDetailUpdateView.as_view(), name='batch-detail-update'),
    path('batches/<uuid:batch_id>/landing-cost/', BatchLandingCostView.as_view(), name='batch-landing-cost'),
    path('products/', ProductListView.as_view(), name='product-list'),
    path('products/search/', ProductSearchView.as_view(), name='product-search'),
    path('products/suggestions/', ProductSuggestionsView.as_view(), name='product-suggestions'),
    path('products/catalog/search/', MasterCatalogSearchView.as_view(), name='product-catalog-search'),
    path('products/<uuid:product_id>/substitutes/', ProductSubstitutesView.as_view(), name='product-substitutes'),
    path('products/<uuid:pk>/', ProductDetailView.as_view(), name='product-detail'),
    path('products/<uuid:pk>/batches/', ProductBatchesView.as_view(), name='product-batches'),
    path('inventory/', InventoryListView.as_view(), name='inventory-list'),
    path('inventory/alerts/', InventoryAlertsView.as_view(), name='inventory-alerts'),
    path('inventory/adjust/', InventoryAdjustView.as_view(), name='inventory-adjust'),
    path('inventory/expiry/', ExpiryListView.as_view(), name='inventory-expiry'),
    path('inventory/expiry/export/', ExpiryExportView.as_view(), name='inventory-expiry-export'),
    path('inventory/expiry/remove/', ExpiryRemoveView.as_view(), name='inventory-expiry-remove'),
    path('inventory/expiry/challans/', ExpiryChallanListCreateView.as_view(), name='inventory-expiry-challans'),
    path('inventory/expiry/challans/<uuid:challan_id>/', ExpiryChallanDetailView.as_view(), name='inventory-expiry-challan-detail'),
    path('inventory/marg-import/', MargImportView.as_view(), name='marg-import'),
    path('inventory/marg-import/<uuid:run_id>/', MargImportRunView.as_view(), name='marg-import-run'),
    path('inventory/marg-import/<uuid:run_id>/answers/', MargImportAnswersView.as_view(), name='marg-import-answers'),
    path('inventory/marg-import/<uuid:run_id>/choices/', MargImportChoicesView.as_view(), name='marg-import-choices'),
    path('inventory/marg-import/<uuid:run_id>/stock-rows/', MargStockRowsView.as_view(), name='marg-import-stock-rows'),
    path('inventory/marg-import/<uuid:run_id>/stock-choices/', MargStockChoicesView.as_view(), name='marg-import-stock-choices'),
    path('inventory/marg-import/<uuid:run_id>/differences/', MargImportDifferencesView.as_view(), name='marg-import-differences'),
    path('inventory/marg-import/<uuid:run_id>/apply/', MargImportApplyView.as_view(), name='marg-import-apply'),
    path('inventory/marg-import/<uuid:run_id>/files/<str:kind>/', MargImportFileView.as_view(), name='marg-import-file'),
    path('inventory/export/excel/', InventoryExportExcelView.as_view(), name='inventory-export-excel'),
    path('inventory/outlet-configs/', OutletProductConfigView.as_view(), name='outlet-product-config'),
    path('inventory/stockledger/batches/', StockLedgerBatchesView.as_view(), name='stockledger-batches'),
    path('batches/<uuid:batch_id>/trace/', BatchTraceView.as_view(), name='batch-trace'),
    path('inventory/batches/assign-supplier/', AssignSupplierView.as_view(), name='batch-assign-supplier'),
    path('inventory/stockledger/products/', StockLedgerProductsView.as_view(), name='stockledger-products'),
    path('inventory/stockledger/health/', StockLedgerHealthView.as_view(), name='stockledger-health'),
    path('inventory/stockledger/', StockLedgerView.as_view(), name='stockledger'),
    path('inventory/batches/availability-check/', BatchAvailabilityCheckView.as_view(), name='batch-availability-check'),
]
