export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) { super(message) }
}
export async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api' + path, {
    method, credentials: 'include',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const text = await response.text()
  let data: any = null
  try { data = text ? JSON.parse(text) : null } catch { /* non-JSON error */ }
  if (!response.ok) throw new ApiError(response.status, data?.message || '请求失败，请检查服务连接', data?.code)
  return data as T
}

