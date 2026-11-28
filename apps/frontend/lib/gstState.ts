/**
 * Is a supply inter-state (IGST) or intra-state (CGST + SGST)? The screen's copy of the server rule in
 * `apps/backend/apps/core/gst_state.py` (the server decides and stores it; keep the two in step).
 *
 * The other party's state comes from: their GSTIN, else their state name (parties are read in the order given: the
 * billing screen passes the customer then the ledger, the purchase screen the supplier's ledger),
 * else the names are compared as typed; nothing known is intra-state. `stateCode` of a party is NOT read: it defaults to
 * 27 whether or not anyone chose it.
 */
import { STATE_CODES } from '@mediflow/constants';

type Party = { gstin?: string | null; state?: string | null } | null | undefined;
type Shop = { gstin?: string | null; state?: string | null; stateCode?: string | null } | null | undefined;

const norm = (s?: string | null) => String(s ?? '').toLowerCase().replace(/&/g, 'and').replace(/[^a-z]/g, '');

const BY_NAME: Record<string, string> = {
    ...Object.fromEntries(Object.entries(STATE_CODES).map(([name, code]) => [norm(name), code])),
    orissa: '21', pondicherry: '34', uttaranchal: '05', chattisgarh: '22', newdelhi: '07', nctofdelhi: '07',
    jammuandkashmir: '01', andamanandnicobar: '35', dadraandnagarhaveli: '26', damananddiu: '26',
};
const VALID = new Set([...Object.values(STATE_CODES), '25', '28', '97']);

export const codeFromGstin = (gstin?: string | null): string => {
    const head = String(gstin ?? '').trim().slice(0, 2);
    return head.length === 2 && VALID.has(head) ? head : '';
};

/** 'Gujarat', ' gujarat ', '24' or '24-Gujarat' -> '24'; unknown -> ''. */
export const codeFromState = (state?: string | null): string => {
    const text = String(state ?? '').trim();
    if (!text) return '';
    const byName = BY_NAME[norm(text)];
    if (byName) return byName;
    const m = text.match(/(?:^|\D)(\d{2})(?!\d)/);
    return m && VALID.has(m[1]) ? m[1] : '';
};

export function isInterstate(shop: Shop, ...parties: Party[]): boolean {
    const home = codeFromState(shop?.state) || codeFromGstin(shop?.gstin) || codeFromState(shop?.stateCode);
    let code = parties.map((p) => codeFromGstin(p?.gstin)).find(Boolean) || '';
    let unmapped = '';
    if (!code) {
        for (const p of parties) {
            const state = String(p?.state ?? '').trim();
            if (!state) continue;
            code = codeFromState(state);
            if (code) break;
            unmapped = unmapped || state;
        }
    }
    if (code && home) return code !== home;
    const homeName = shop?.state;
    return !!(unmapped && homeName && norm(unmapped) !== norm(homeName));
}
