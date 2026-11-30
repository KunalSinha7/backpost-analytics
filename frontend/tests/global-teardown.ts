import { firstSuperuser, firstSuperuserPassword } from "./config.ts"

// Specs share the dev database, and several create users without deleting
// them (#53). Remove every account matching the shape `randomEmail()` makes
// (tests/utils/random.ts) once the whole run is over. The pattern is strict
// on purpose: anything a human created must never match it.
//
// Cleanup is best-effort: a failure here warns rather than failing a run
// whose specs all passed. Don't run two suites against one stack at once:
// the first to finish deletes users the other is still using.
const GENERATED_EMAIL = /^test_[0-9a-z]+@example\.com$/

const apiUrl =
  process.env.VITE_API_URL ??
  process.env.PLAYWRIGHT_BASE_URL ??
  "http://localhost:8000"

async function api(path: string, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(`${apiUrl}/api/v1${path}`, init)
  if (!response.ok) {
    throw new Error(`${init.method ?? "GET"} ${path} -> ${response.status}`)
  }
  return response
}

export default async function globalTeardown(): Promise<void> {
  try {
    await removeGeneratedUsers()
  } catch (error) {
    console.warn(`global-teardown: cleanup skipped (${error})`)
  }
}

async function removeGeneratedUsers(): Promise<void> {
  const login = await api("/login/access-token", {
    method: "POST",
    body: new URLSearchParams({
      username: firstSuperuser,
      password: firstSuperuserPassword,
    }),
  })
  const { access_token } = await login.json()
  const headers = { Authorization: `Bearer ${access_token}` }

  // Collect first, delete after: deleting while paging would shift offsets.
  const doomed: string[] = []
  for (let skip = 0; ; skip += 100) {
    const page = await (
      await api(`/users/?skip=${skip}&limit=100`, { headers })
    ).json()
    for (const user of page.data) {
      if (GENERATED_EMAIL.test(user.email)) doomed.push(user.id)
    }
    if (skip + page.data.length >= page.count || page.data.length === 0) break
  }

  let removed = 0
  for (const id of doomed) {
    try {
      await api(`/users/${id}`, { method: "DELETE", headers })
      removed++
    } catch (error) {
      // 404: a spec deleted it after we listed it. Anything else: keep going.
      if (!String(error).endsWith("404")) {
        console.warn(`global-teardown: ${error}`)
      }
    }
  }
  console.log(`global-teardown: removed ${removed} generated test users`)
}
