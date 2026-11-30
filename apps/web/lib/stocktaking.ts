import type { SelectOption } from "@/components/ui/select";

export type StocktakingState = "draft" | "discarded" | "posted" | "reversed";

export interface StocktakingOptions {
  can_create: boolean;
  warehouses: SelectOption[];
}

export interface StocktakingSheetItem {
  item_id: string;
  item_code: string;
  item_name: string;
  base_unit: string;
  system_quantity: number;
  latest_movement_date: string | null;
}

export interface StocktakingSheetResponse {
  warehouse_id: string;
  warehouse_name: string;
  as_of: string;
  items: StocktakingSheetItem[];
}

export interface StocktakingRow {
  id: string;
  draft_id: string | null;
  source_reference: string;
  date: string;
  warehouse_name: string;
  counted_item_count: number;
  variance_item_count: number;
  shortage_count: number;
  surplus_count: number;
  reference: string;
  description: string;
  state: StocktakingState;
}

export const stocktakingStates = {
  draft: { label: "پیش‌نویس", tone: "warning" },
  posted: { label: "ثبت‌شده", tone: "success" },
  discarded: { label: "کنار گذاشته‌شده", tone: "neutral" },
  reversed: { label: "برگشت‌خورده", tone: "neutral" },
} as const;
