export async function request(
  path,
  { token, body, method, signal, download = false } = {},
) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (path === "/mock/staff") headers["X-Demo"] = "synthetic";
  if (body != null) headers["Content-Type"] = "application/json";
  const result = await fetch("/api/v1" + path, {
    method: method || (body == null ? "GET" : "POST"),
    body: body == null ? undefined : JSON.stringify(body),
    headers,
    signal,
    cache: "no-store",
    credentials: "omit",
  });
  if (!result.ok) {
    const e = await result.json().catch(() => null);
    throw new Error(e?.message || "请求未成功，请重试");
  }
  if (!download) return result.json();
  const file = URL.createObjectURL(await result.blob());
  const a = document.createElement("a");
  a.href = file;
  a.download = "leads." + path.split("/").at(-1);
  a.click();
  setTimeout(() => URL.revokeObjectURL(file), 2000);
}

export const choices = (obj) =>
  Object.entries(obj).map(([value, label]) => ({ value, label }));
export function shanghai(iso) {
  return new Date(new Date(iso).getTime() + 8 * 3600000).toISOString();
}
export const dateTime = (iso) =>
  iso ? shanghai(iso).slice(5, 16).replace("T", " ") : "—";
export const daysAfter = (day, n) =>
  new Date(Date.parse(day + "T00:00:00.000Z") + n * 86400000)
    .toISOString()
    .slice(0, 10);
export const tone = {
  new: "gray",
  collecting: "gold",
  complete: "blue",
  booked: "green",
  interviewed: "purple",
  hired: "green",
  rejected: "gray",
  handoff: "gold",
};
