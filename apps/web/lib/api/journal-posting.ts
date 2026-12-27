import { ApiRequestError } from './client';
import { fixedAssetsApi } from './fixed-assets';
import { journalsApi, type Journal, type JournalSummary } from './journals';

type Draft = Pick<Journal, 'id' | 'version' | 'digest' | 'asset_posting'>;

export async function reviewDraft(companyId: string, row: JournalSummary, signal: AbortSignal) {
  const target = row.asset_posting;
  let journal: Journal;
  if (!target) {
    journal = await journalsApi.get(companyId, row.id, signal);
  } else if (target.module === 'asset_depreciation') {
    const record = await fixedAssetsApi.depreciation(companyId, target.asset_id, target.fiscal_year, target.month, signal);
    journal = record.journal;
  } else if (target.module === 'asset_impairment') {
    journal = (await fixedAssetsApi.impairment(companyId, target.asset_id, row.id, signal)).journal;
  } else {
    journal = (await fixedAssetsApi.retirement(companyId, target.asset_id, signal)).journal;
  }
  if (!journal.can_post || journal.status !== 'draft' || journal.id !== row.id ||
    journal.version !== row.version || journal.digest !== row.digest) {
    throw new ApiRequestError(409, 'conflict', 'journal version changed', 'version');
  }
  return journal;
}

export async function postDraft(companyId: string, draft: Draft) {
  const target = draft.asset_posting;
  if (!target) return journalsApi.post(companyId, draft);
  if (target.module === 'asset_depreciation') {
    const record = await fixedAssetsApi.postDepreciation(companyId, target.asset_id, target.fiscal_year, target.month, draft);
    return record.journal;
  }
  if (target.module === 'asset_impairment') {
    return (await fixedAssetsApi.postImpairment(companyId, target.asset_id, draft)).journal;
  }
  return (await fixedAssetsApi.postRetirement(companyId, target.asset_id, draft)).journal;
}
