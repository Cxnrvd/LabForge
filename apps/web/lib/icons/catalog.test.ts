import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import {
  applyVendorMetadata,
  getVendorCatalog,
  getVendorCatalogVersion,
  lookupVendor,
  searchVendors,
  VENDOR_CATALOG,
  vendorsByCategory,
} from "./catalog";

const apiList = JSON.parse(
  readFileSync(
    resolve(__dirname, "../../../api/labforge_core/catalog/vendors.json"),
    "utf8",
  ),
) as Array<{
  id: string;
  label: string;
  category: string;
  description: string;
  aliases: string[];
  versions: string[];
}>;

describe("vendor catalog", () => {
  it("bundled icons and the API list describe the same vendors", () => {
    const web = VENDOR_CATALOG.map((v) => ({
      id: v.id,
      label: v.label,
      category: v.category,
    }));
    const api = apiList.map((v) => ({
      id: v.id,
      label: v.label,
      category: v.category,
    }));
    expect(api).toEqual(web);
  });

  it("overlays API metadata, keeps icons, and bumps the version", () => {
    const before = getVendorCatalogVersion();
    const first = apiList[0]!;
    applyVendorMetadata([
      { ...first, label: "Renamed by API" },
      { ...apiList[1]!, id: "brand-new", aliases: [] },
    ]);
    expect(getVendorCatalogVersion()).toBe(before + 1);
    expect(lookupVendor(first.id)?.label).toBe("Renamed by API");
    expect(lookupVendor(first.id)?.renderer).toBeDefined();
    // A vendor with no bundled icon still gets a usable generic one.
    expect(lookupVendor("brand-new")?.renderer.kind).toBe("lucide");
    expect(getVendorCatalog()).toHaveLength(2);
    // Put the full list back so other tests see the real catalog.
    applyVendorMetadata(apiList);
  });

  it("ignores an empty API answer", () => {
    const v = getVendorCatalogVersion();
    applyVendorMetadata([]);
    expect(getVendorCatalogVersion()).toBe(v);
  });
});

describe("catalog overrides", () => {
  it("hides a vendor from search and the picker but still resolves it for existing nodes", () => {
    applyVendorMetadata(
      apiList.map((v) =>
        v.id === "splunk"
          ? { ...v, hidden: true, pinned_image: "splunk/splunk:9.3.0" }
          : v,
      ),
    );
    try {
      expect(searchVendors("splunk").some((v) => v.id === "splunk")).toBe(
        false,
      );
      expect(
        Object.values(vendorsByCategory())
          .flat()
          .some((v) => v.id === "splunk"),
      ).toBe(false);
      const entry = lookupVendor("splunk");
      expect(entry?.hidden).toBe(true);
      expect(entry?.pinnedImage).toBe("splunk/splunk:9.3.0");
    } finally {
      applyVendorMetadata(apiList);
    }
    expect(searchVendors("splunk").some((v) => v.id === "splunk")).toBe(true);
    expect(lookupVendor("splunk")?.pinnedImage).toBeNull();
  });
});
