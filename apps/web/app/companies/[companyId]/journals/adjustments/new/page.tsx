import { NotebookIcon } from '@phosphor-icons/react/dist/ssr/Notebook';
import { JournalEditorView } from '@/components/ledger/journal-editor-view';
import { adjustmentLabels } from '@/lib/period-adjustment-labels';
import { PageHeader } from '@/components/ui/page-header';
import { WorkflowLinks } from '@/components/ui/workflow-links';
import { RequirePermission } from '@/components/workspace/require-permission';
import type { PeriodAdjustmentKind } from '@/lib/api/journals';

export default async function Page({params,searchParams}: {params: Promise<{companyId:string}>;searchParams: Promise<{kind?:string}>}) {
  const {companyId} = await params;
  const {kind} = await searchParams;
  return <RequirePermission module="journals" action="create">{kind && Object.hasOwn(adjustmentLabels,kind) ?
    <JournalEditorView key={kind} adjustment adjustmentKind={kind as PeriodAdjustmentKind}/> :
    <><PageHeader icon={<NotebookIcon size={24}/>} title="تعدیل جدید دوره"/><WorkflowLinks label="تعدیلات دوره" links={Object.entries(adjustmentLabels).map(([value,label])=>({label,href:`/companies/${companyId}/journals/adjustments/new?kind=${value}`}))}/></>}</RequirePermission>;
}
