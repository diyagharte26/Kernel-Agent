import { describe, expect, it } from "vitest";
import { ROLES } from "./builtinRoles";

/* The welcome page lists the built-in role profiles by hand. These are the real ones, read from backend/profiles/. */
const FILES = import.meta.glob("../../../backend/profiles/*.md", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

const field = (text: string, key: string): string => (new RegExp(`^${key}:\\s*(.*)$`, "m").exec(text)?.[1] ?? "").trim();

const builtin = Object.values(FILES).map((text) => ({
  name: field(text, "name"), title: field(text, "title"), icon: field(text, "icon"), readOnly: field(text, "read_only") === "true",
}));

describe("the roles on the welcome page", () => {
  it("found the profile files", () => {
    expect(builtin.length).toBeGreaterThan(0);
  });

  it("are exactly the built-in profiles", () => {
    expect(ROLES.map((r) => r.name).sort()).toEqual(builtin.map((b) => b.name).sort());
  });

  it("show each profile's title, icon and access as the profile file sets them", () => {
    for (const role of ROLES) {
      const file = builtin.find((b) => b.name === role.name);
      expect(file, role.name).toBeDefined();
      expect({ title: role.title, icon: role.icon, readOnly: role.readOnly }, role.name)
        .toEqual({ title: file!.title, icon: file!.icon, readOnly: file!.readOnly });
    }
  });
});
