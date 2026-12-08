"use client";

import { useState } from "react";
import { inventoryUnitsPath, type InventoryUnitNode, type InventoryUnits } from "@/lib/inventory";
import { useCommand } from "./use-command";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";

const ROOT_PARENT = "__root__";

export function useInventoryUnits() {
  const workspace = useWorkspace();
  const path = workspace.companyPath(inventoryUnitsPath);
  const units = useResource<InventoryUnits>(path);
  const command = useCommand();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [parentKey, setParentKey] = useState(ROOT_PARENT);
  const canAdd = units.data?.can_create === true;
  const canSave = canAdd && name.trim().length > 0;

  const tree: InventoryUnitNode[] =
    units.data?.tree ??
    (units.data?.items ?? []).map((unitName) => ({
      id: null,
      name: unitName,
      parent_id: null,
      children: [],
    }));

  const parentOptions = [
    { value: ROOT_PARENT, label: "واحد اصلی (بدون والد)" },
    ...tree.map((node) => ({
      value: node.id ? `id:${node.id}` : `name:${node.name}`,
      label: node.name,
    })),
  ];

  return {
    units,
    tree,
    parentOptions,
    command,
    canAdd,
    canSave,
    open,
    name,
    parentKey,
    show(parent?: InventoryUnitNode) {
      setName("");
      setParentKey(
        parent ? (parent.id ? `id:${parent.id}` : `name:${parent.name}`) : ROOT_PARENT,
      );
      command.clearError();
      setOpen(true);
    },
    close() {
      if (!command.busy) setOpen(false);
    },
    change(value: string) {
      setName(value);
      command.clearError();
    },
    changeParent(value: string) {
      setParentKey(value);
      command.clearError();
    },
    save() {
      if (!canSave) return;
      const body: { name: string; parent_id?: string; parent_name?: string } = {
        name: name.trim(),
      };
      if (parentKey.startsWith("id:")) {
        body.parent_id = parentKey.slice(3);
      } else if (parentKey.startsWith("name:")) {
        body.parent_name = parentKey.slice(5);
      }
      void command.run(path, { body }, () => {
        setOpen(false);
        units.refresh();
      }, "واحد اضافه شد.");
    },
  };
}
