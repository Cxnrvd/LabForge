/** The most specific nav href that matches the path, so /build/generate lights up Launch and not Canvas too. */
export function activeNavHref(
  pathname: string,
  hrefs: string[],
): string | undefined {
  return hrefs
    .filter((h) =>
      h === "/"
        ? pathname === "/"
        : pathname === h || pathname.startsWith(`${h}/`),
    )
    .sort((a, b) => b.length - a.length)[0];
}
