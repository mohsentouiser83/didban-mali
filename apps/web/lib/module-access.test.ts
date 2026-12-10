import { describe, expect, it } from "vitest";
import {
  applyAccessPreset,
  countAccessOverrides,
  effectiveModuleAccess,
  roleDefaultAllows,
} from "./module-access";

describe("module access matrix helpers", () => {
  it("mirrors server role defaults", () => {
    expect(roleDefaultAllows("viewer", "view")).toBe(true);
    expect(roleDefaultAllows("viewer", "delete")).toBe(false);
    expect(roleDefaultAllows("advisor", "edit")).toBe(true);
  });

  it("lets explicit overrides win and reports their source", () => {
    const access = { treasury: { delete: true, edit: false } };
    expect(effectiveModuleAccess("viewer", access, "treasury", "delete")).toEqual({ allowed: true, explicit: true });
    expect(effectiveModuleAccess("advisor", access, "treasury", "edit")).toEqual({ allowed: false, explicit: true });
    expect(effectiveModuleAccess("advisor", access, "treasury", "create")).toEqual({ allowed: true, explicit: false });
  });

  it("applies presets per module and resets to role", () => {
    const viewOnly = applyAccessPreset({}, ["reports", "periods"], "view_only");
    expect(viewOnly.reports).toEqual({ view: true, create: false, edit: false, delete: false });
    expect(countAccessOverrides(viewOnly)).toBe(8);
    const reset = applyAccessPreset(viewOnly, ["reports"], "role");
    expect(reset.reports).toBeUndefined();
    expect(reset.periods?.view).toBe(true);
  });
});
