"use client";

import { Fragment, useState } from "react";
import { CaretLeftIcon, PlusIcon, RulerIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableRowHeader } from "@/components/ui/table";
import { useInventoryUnits } from "@/hooks/use-inventory-units";
import { useWorkspace } from "@/hooks/workspace";
import { cn, persian } from "@/lib/utils";
import { NoCompany, PageHeader, Panel } from "./page-parts";

export function InventoryUnitsView() {
  const { company } = useWorkspace();
  return company ? <InventoryUnitsSettings key={company.id} /> : <NoCompany />;
}

function InventoryUnitsSettings() {
  const view = useInventoryUnits();
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const expandableRoots = view.tree.filter((root) => root.children.length > 0);
  const hasExpandableNodes = expandableRoots.length > 0;
  const allCollapsed = hasExpandableNodes && expandableRoots.every((root) => collapsed[root.id ?? root.name]);

  function toggleExpand(key: string) {
    setCollapsed((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  function expandAll() {
    setCollapsed({});
  }

  function collapseAll() {
    const next: Record<string, boolean> = {};
    for (const root of expandableRoots) {
      next[root.id ?? root.name] = true;
    }
    setCollapsed(next);
  }

  return (
    <>
      <PageHeader
        title="واحدهای کالا"
        icon={RulerIcon}
        action={view.canAdd && (
          <Button onClick={() => view.show()}>
            <PlusIcon size={18} aria-hidden />
            افزودن واحد
          </Button>
        )}
      />
      <Panel>
        {hasExpandableNodes && (
          <div className="mb-3 flex flex-wrap justify-end gap-2">
            <Button variant="ghost" onClick={allCollapsed ? expandAll : collapseAll}>
              {allCollapsed ? "باز کردن همه" : "بستن همه"}
            </Button>
          </div>
        )}
        {view.units.loading ? <LoadingState /> : view.units.error ? (
          <ErrorState message={view.units.error.message} />
        ) : (
          <Table aria-label="واحدهای کالا" title="واحدهای کالا">
            <TableHeader>
              <TableRow>
                <TableHead>نام واحد</TableHead>
                <TableHead>سطح</TableHead>
                {view.canAdd && <TableHead>عملیات</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {view.tree.map((root) => {
                const rootKey = root.id ?? root.name;
                const hasChildren = root.children.length > 0;
                const expanded = hasChildren && !collapsed[rootKey];
                return (
                  <Fragment key={rootKey}>
                    <TableRow>
                      <TableRowHeader>
                        <div className="flex items-center gap-1.5">
                          {hasChildren ? (
                            <Button
                              variant="ghost"
                              aria-expanded={expanded}
                              aria-label={`${expanded ? "بستن" : "باز کردن"} ${root.name}`}
                              onClick={() => toggleExpand(rootKey)}
                              className="size-6 min-h-0 rounded-md p-0"
                            >
                              <CaretLeftIcon
                                size={14}
                                weight="bold"
                                aria-hidden
                                className={cn(
                                  "transition-transform duration-200 ease-interface motion-reduce:transition-none",
                                  expanded && "-rotate-90",
                                )}
                              />
                            </Button>
                          ) : (
                            <span className="inline-block size-6 shrink-0" aria-hidden />
                          )}
                          <span className="font-medium text-foreground">{root.name}</span>
                        </div>
                      </TableRowHeader>
                      <TableCell>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone="primary">واحد اصلی</Badge>
                          {hasChildren && (
                            <Badge tone="neutral">{persian(root.children.length)} واحد فرعی</Badge>
                          )}
                        </div>
                      </TableCell>
                      {view.canAdd && (
                        <TableCell>
                          <Button
                            variant="ghost"
                            className="min-h-8 px-2.5 py-1 text-xs text-primary hover:bg-primary-soft hover:text-primary"
                            onClick={() => view.show(root)}
                          >
                            <PlusIcon size={14} aria-hidden />
                            افزودن واحد فرعی
                          </Button>
                        </TableCell>
                      )}
                    </TableRow>
                    {expanded && root.children.map((child) => (
                      <TableRow key={child.id ?? child.name}>
                        <TableRowHeader>
                          <div className="flex items-center gap-1.5 ps-6">
                            <span className="inline-block size-6 shrink-0" aria-hidden />
                            <span>{child.name}</span>
                          </div>
                        </TableRowHeader>
                        <TableCell>
                          <Badge tone="neutral">واحد فرعی · {root.name}</Badge>
                        </TableCell>
                        {view.canAdd && <TableCell />}
                      </TableRow>
                    ))}
                  </Fragment>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Panel>
      <Drawer
        title="افزودن واحد"
        open={view.open}
        onOpenChange={(open) => { if (!open) view.close(); }}
        footer={
          <Button form="add-inventory-unit" type="submit" disabled={!view.canSave} busy={view.command.busy}>
            ذخیره
          </Button>
        }
      >
        <Form
          id="add-inventory-unit"
          fieldErrors={view.command.error?.fields}
          onSubmit={(event) => {
            event.preventDefault();
            view.save();
          }}
        >
          <Field id="inventory-unit-parent" name="parent_id" label="واحد اصلی والد">
            <Select
              id="inventory-unit-parent"
              searchable
              value={view.parentKey}
              options={view.parentOptions}
              onValueChange={view.changeParent}
            />
          </Field>
          <Field id="inventory-unit-name" name="name" label="نام واحد" required>
            <Input id="inventory-unit-name" required maxLength={40} value={view.name}
              onChange={(event) => view.change(event.target.value)} />
          </Field>
          <FormMessage error>{view.command.error?.message}</FormMessage>
        </Form>
      </Drawer>
    </>
  );
}
