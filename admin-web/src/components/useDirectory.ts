import { useState } from "react";
import { query } from "../api/client";
import { useDebounced, useResource } from "../api/hooks";
import type { Page } from "../api/types";

/** Search + province/district filter + paging for a directory list endpoint. */
export function useDirectory<T>(path: string, extra: Record<string, string | boolean | undefined> = {}) {
  const [search, setSearch] = useState("");
  const [location, setLocation] = useState({ province: "", district: "" });
  const [page, setPage] = useState(1);
  const debouncedSearch = useDebounced(search);
  const debouncedDistrict = useDebounced(location.district);
  const resource = useResource<Page<T>>(
    `${path}${query({ search: debouncedSearch, province: location.province, district: debouncedDistrict, page, ...extra })}`,
  );
  return {
    resource,
    search,
    setSearch: (value: string) => { setSearch(value); setPage(1); },
    location,
    setLocation: (value: { province: string; district: string }) => { setLocation(value); setPage(1); },
    page,
    setPage,
  };
}
