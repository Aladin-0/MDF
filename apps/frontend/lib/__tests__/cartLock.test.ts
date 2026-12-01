import { applyCartLockToProduct, batchRemainingStock, reservedBatchUnitsMap } from '@/lib/cartLine';
import type { ProductSearchResult } from '@/types';

describe('Live cart stock lock (Option A)', () => {
    it('deducts batch X (3) and keeps batch Y (10) available across open bill drafts', () => {
        const product: ProductSearchResult = {
            id: 'prod-a',
            name: 'PARACIP 125MG',
            composition: 'Paracetamol',
            manufacturer: 'Cipla',
            category: 'Syrup',
            drugType: 'allopathy',
            scheduleType: 'OTC',
            hsnCode: '3004',
            gstRate: 12,
            packSize: 1,
            packUnit: 'bottle',
            packType: 'Bottle',
            barcode: '',
            isFridge: false,
            isDiscontinued: false,
            mrp: 40,
            saleRate: 40,
            outletProductId: 'op-1',
            totalStock: 13,
            nearestExpiry: '2099-12-31',
            isLowStock: false,
            hasStock: true,
            totalQtyStrips: 13,
            totalQtyLoose: 0,
            batches: [
                {
                    id: 'batch-x',
                    outletId: 'o1',
                    outletProductId: 'op-1',
                    batchNo: 'X',
                    expiryDate: '2099-12-31',
                    mrp: 40,
                    purchaseRate: 25,
                    saleRate: 40,
                    qtyStrips: 3,
                    qtyLoose: 0,
                    packSize: 1,
                    packUnit: 'bottle',
                    packType: 'Bottle',
                    isActive: true,
                    createdAt: '2026-01-01',
                },
                {
                    id: 'batch-y',
                    outletId: 'o1',
                    outletProductId: 'op-1',
                    batchNo: 'Y',
                    expiryDate: '2099-12-31',
                    mrp: 40,
                    purchaseRate: 25,
                    saleRate: 40,
                    qtyStrips: 10,
                    qtyLoose: 0,
                    packSize: 1,
                    packUnit: 'bottle',
                    packType: 'Bottle',
                    isActive: true,
                    createdAt: '2026-01-01',
                },
            ],
        };

        const drafts = {
            'draft-1': {
                id: 'draft-1',
                cart: [{ batchId: 'batch-x', qtyStrips: 3, qtyLoose: 0, packSize: 1 } as any],
            },
            'draft-2': {
                id: 'draft-2',
                cart: [{ batchId: 'batch-y', qtyStrips: 4, qtyLoose: 0, packSize: 1 } as any],
            },
        };

        const reserved = reservedBatchUnitsMap(drafts);
        expect(reserved['batch-x']).toBe(3);
        expect(reserved['batch-y']).toBe(4);

        const locked = applyCartLockToProduct(product, reserved);
        expect(locked.batches.find((b) => b.id === 'batch-x')?.qtyStrips).toBe(0);
        expect(locked.batches.find((b) => b.id === 'batch-y')?.qtyStrips).toBe(6);
        expect(locked.totalStock).toBe(6);
    });

    it('excludes the line being edited in InlineRowEditor while keeping other drafts locked', () => {
        const drafts = {
            'draft-1': {
                id: 'draft-1',
                cart: [{ batchId: 'batch-y', qtyStrips: 6, qtyLoose: 0, packSize: 1 } as any],
            },
            'draft-2': {
                id: 'draft-2',
                cart: [{ batchId: 'batch-y', qtyStrips: 2, qtyLoose: 0, packSize: 1 } as any],
            },
        };

        const reserved = reservedBatchUnitsMap(drafts, { draftId: 'draft-1', batchId: 'batch-y' });
        expect(reserved['batch-y']).toBe(2);

        const rem = batchRemainingStock({ qtyStrips: 10, qtyLoose: 0, packSize: 1 }, reserved['batch-y']);
        expect(rem.qtyStrips).toBe(8);
    });
});
