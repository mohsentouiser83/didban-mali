"use client";
import { useState, type ChangeEvent } from "react";
import { UserCircleGearIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input, Textarea } from "@/components/ui/input";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import { useCommand } from "@/hooks/use-command";
import { listItems, type ResourceList, type Role } from "@/lib/api";
import { accessActions, accessModules, type ModuleAccess, type AccessAction, type AccessModule } from "@/lib/module-access";
import { Panel, PageHeader } from "./page-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableRowHeader } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

export function RolesView() {
  const w = useWorkspace();
  return w.company ? <RoleWorkspace key={`${w.user?.id}:${w.company.id}`} /> : null;
}

function RoleWorkspace() {
  const workspace = useWorkspace();
  const roles = useResource<ResourceList<Role>>(workspace.companyPath("roles"));
  const command = useCommand();
  const [selected, setSelected] = useState<Role | null>(null);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState({ name: "", description: "", module_access: {} as ModuleAccess });
  const open = (role?: Role) => {
    setSelected(role || null);
    setDraft(role ? { name: role.name, description: role.description, module_access: role.module_access || {} } : { name: "", description: "", module_access: {} });
    setAdding(!role);
  };
  const save = async () => {
    const path = workspace.companyPath(selected ? `roles/${selected.id}` : "roles");
    await command.run(path, { method: selected ? "PATCH" : "POST", version: selected?.version, body: draft }, () => { setAdding(false); setSelected(null); roles.refresh(); }, "نقش ذخیره شد.");
  };
  const change = (module: AccessModule, action: AccessAction, value: string) => setDraft((current) => ({ ...current, module_access: { ...current.module_access, [module]: { ...current.module_access[module], [action]: value === "default" ? undefined : value === "allow" } } }));
  const editorOpen = adding || !!selected;
  return <>
    <PageHeader title="نقش‌ها" icon={UserCircleGearIcon} action={<Button onClick={() => open()}>نقش جدید</Button>} />
    <Panel>
      {roles.loading ? null : <Table><TableHeader><TableRow><TableHead>نقش</TableHead><TableHead>قابلیت‌ها</TableHead><TableHead>عملیات</TableHead></TableRow></TableHeader><TableBody>{listItems(roles.data).map((role) => <TableRow key={role.id}><TableRowHeader>{role.name}<span className="block text-xs text-muted">{role.description}</span></TableRowHeader><TableCell><Badge>{Object.values(role.module_access || {}).flatMap((actions) => Object.values(actions || {})).filter(Boolean).length.toLocaleString("fa-IR")} مجوز فعال</Badge></TableCell><TableCell><Button variant="secondary" onClick={() => open(role)}>ویرایش</Button></TableCell></TableRow>)}</TableBody></Table>}
    </Panel>
    <Drawer title={selected?.name || "نقش جدید"} open={editorOpen} onOpenChange={(value) => { if (!value) { setAdding(false); setSelected(null); } }} className="sm:max-w-4xl">
      <Form className="space-y-5" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <Field id="role-name" label="نام نقش" required><Input id="role-name" value={draft.name} onChange={(event: ChangeEvent<HTMLInputElement>) => setDraft({ ...draft, name: event.target.value })} /></Field>
        <Field id="role-description" label="شرح"><Textarea id="role-description" value={draft.description} onChange={(event: ChangeEvent<HTMLTextAreaElement>) => setDraft({ ...draft, description: event.target.value })} /></Field>
        <div className="overflow-x-auto rounded-control border border-border"><Table><TableHeader><TableRow><TableHead>ماژول</TableHead>{accessActions.map((action) => <TableHead key={action.value}>{action.label}</TableHead>)}</TableRow></TableHeader><TableBody>{accessModules.map((module) => <TableRow key={module.value}><TableRowHeader>{module.label}</TableRowHeader>{accessActions.map((action) => { const current = draft.module_access[module.value]?.[action.value]; return <TableCell key={action.value}><DropdownMenu><DropdownMenuTrigger asChild><Button variant="secondary">{current === undefined ? "طبق پیش‌فرض" : current ? "مجاز" : "غیرمجاز"}</Button></DropdownMenuTrigger><DropdownMenuContent><DropdownMenuLabel>{module.label} — {action.label}</DropdownMenuLabel><DropdownMenuRadioGroup value={current === undefined ? "default" : current ? "allow" : "deny"} onValueChange={(value) => change(module.value, action.value, value)}><DropdownMenuRadioItem value="default">طبق نقش پایه</DropdownMenuRadioItem><DropdownMenuRadioItem value="allow">مجاز</DropdownMenuRadioItem><DropdownMenuRadioItem value="deny">غیرمجاز</DropdownMenuRadioItem></DropdownMenuRadioGroup></DropdownMenuContent></DropdownMenu></TableCell>; })}</TableRow>)}</TableBody></Table></div>
        <Button type="submit" busy={command.busy}>ذخیره نقش</Button>
      </Form>
    </Drawer>
  </>;
}

export default RolesView;
