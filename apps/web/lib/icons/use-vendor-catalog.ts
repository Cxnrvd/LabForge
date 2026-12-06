"use client";

import * as React from "react";

import { useVendors } from "@/lib/api/hooks";
import {
  applyVendorMetadata,
  getVendorCatalogVersion,
  subscribeVendorCatalog,
} from "@/lib/icons/catalog";

/** Re-render the calling component when the vendor list from the API has been applied. */
export function useVendorCatalogVersion(): number {
  return React.useSyncExternalStore(
    subscribeVendorCatalog,
    getVendorCatalogVersion,
    () => 0,
  );
}

/** Mount once near the root. Fetches the vendor list and overlays it on the bundled icons. */
export function useVendorCatalogSync(): void {
  const { data } = useVendors();
  React.useEffect(() => {
    if (data) applyVendorMetadata(data);
  }, [data]);
}
