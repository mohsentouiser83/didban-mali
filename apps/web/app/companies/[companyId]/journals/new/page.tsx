import { JournalEditorView } from '@/components/ledger/journal-editor-view';
import { RequirePermission } from '@/components/workspace/require-permission';
import { NotebookIcon } from '@phosphor-icons/react/dist/ssr/Notebook';
import { PageHeader } from '@/components/ui/page-header';
import { WorkflowLinks } from '@/components/ui/workflow-links';
import { kindLabel } from '@/lib/journal-format';

const kinds = ['manual','opening','closing'] as const;

export default async function Page({params,searchParams}: {params: Promise<{companyId:string}>;searchParams: Promise<{kind?:string}>}) {
  const {companyId}=await params;
  const {kind}=await searchParams;
  const selected=kinds.find(value=>value===kind);
  return <RequirePermission module="journals" action="create">{selected ?
    <JournalEditorView key={selected} initialKind={selected}/> :
    <><PageHeader icon={<NotebookIcon size={24}/>} title="سند حسابداری جدید"/><WorkflowLinks label="ثبت سند" links={kinds.map(value=>({label:`ثبت سند ${kindLabel[value]}`,href:`/companies/${companyId}/journals/new?kind=${value}`}))}/></>}</RequirePermission>;
}
