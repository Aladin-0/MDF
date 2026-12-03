/** The Credit screen's "Record Payment" and "Edit Credit Limit": what they send, and what the cashier sees. */
import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import RecordCreditPaymentModal from '@/components/credit/RecordCreditPaymentModal';
import EditCreditLimitModal from '@/components/credit/EditCreditLimitModal';
import { creditApi } from '@/lib/apiClient';

const account = (id: string, owes: number) => ({
    id, customerId: `c-${id}`, creditLimit: 900, totalOutstanding: owes, customer: { id: `c-${id}`, name: `Customer ${id}`, phone: '' },
});
const record = jest.fn();
const setLimit = jest.fn();
jest.mock('@/hooks/useCredit', () => ({
    useCreditAccounts: () => ({ data: [{ id: 'a1', customerId: 'c-a1', creditLimit: 900, totalOutstanding: 100, customer: { id: 'c-a1', name: 'Customer a1', phone: '' } }] }),
    useRecordCreditPayment: () => ({ mutateAsync: record, isPending: false }),
    useUpdateCreditLimit: () => ({ mutateAsync: setLimit, isPending: false }),
}));
jest.mock('@/store/authStore', () => ({ useAuthStore: (pick: any) => pick({ outlet: { name: 'Shop' } }) }));

describe('what the screen sends', () => {
    beforeEach(() => { global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => ({}) }) as any; });
    const sent = () => JSON.parse((global.fetch as jest.Mock).mock.calls[0][1].body);

    it('records a payment with the names the server reads, the outlet, the reference and the notes', async () => {
        await creditApi.recordPayment({ creditAccountId: 'a1', outletId: 'o1', amount: 50, mode: 'upi', reference: 'R1', notes: 'n', paymentDate: '2026-11-28' });
        expect(sent()).toEqual({ creditAccountId: 'a1', outletId: 'o1', amount: 50, mode: 'upi', reference: 'R1', notes: 'n', paymentDate: '2026-11-28' });
    });

    it('changes a limit on the customer, in the open outlet', async () => {
        await creditApi.updateCreditLimit('c-a1', 1500, 'o1');
        expect((global.fetch as jest.Mock).mock.calls[0][0]).toContain('/credit/c-a1/limit/');
        expect(sent()).toEqual({ creditLimit: 1500, outletId: 'o1' });
    });
});

describe('the popups', () => {
    beforeEach(() => { record.mockReset().mockResolvedValue({}); setLimit.mockReset(); });

    it('edit limit: opens with the current limit, sends the customer, and shows why it was refused', async () => {
        setLimit.mockRejectedValue({ detail: 'You do not have permission to perform this action.' });
        const close = jest.fn();
        render(<EditCreditLimitModal isOpen accountId="a1" onClose={close} />);
        expect(screen.getByRole('spinbutton')).toHaveValue(900);
        fireEvent.click(screen.getByRole('button', { name: /update limit/i }));
        await screen.findByText('You do not have permission to perform this action.');
        expect(setLimit).toHaveBeenCalledWith({ customerId: 'c-a1', newLimit: 900 });
        expect(close).not.toHaveBeenCalled();
    });

    it('record payment: works for an account the outlet list does not hold, and forgets the last customer', async () => {
        const view = render(<RecordCreditPaymentModal isOpen accountId="x9" account={account('x9', 250)} onClose={jest.fn()} />);
        expect(screen.getByRole('spinbutton')).toHaveValue(250);
        fireEvent.change(screen.getByRole('spinbutton'), { target: { value: '40' } });
        view.rerender(<RecordCreditPaymentModal isOpen accountId="y2" account={account('y2', 75)} onClose={jest.fn()} />);
        expect(screen.getByRole('spinbutton')).toHaveValue(75);
        fireEvent.click(screen.getByRole('button', { name: /record payment/i }));
        await waitFor(() => expect(record).toHaveBeenCalled());
        expect(record.mock.calls[0][0]).toMatchObject({ accountId: 'y2', payload: { amount: 75, mode: 'cash' } });
    });
});
