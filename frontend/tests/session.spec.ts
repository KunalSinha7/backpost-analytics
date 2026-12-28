import { expect, test } from "@playwright/test"
import { createUser } from "./utils/privateApi"
import { randomEmail, randomPassword } from "./utils/random"
import { logInUser } from "./utils/user"

// #46: a stored token is not proof of a session. The _layout guard must check
// it against /users/me and react to *why* that fails.

test.describe("Session validation", () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test("Token for a deleted user redirects to /login", async ({ page }) => {
    const email = randomEmail()
    const password = randomPassword()
    await createUser({ email, password })
    await logInUser(page, email, password)

    // Delete the account behind the browser's back; the token stays valid
    // as a JWT but now resolves to no user (backend answers 404).
    const token = await page.evaluate(() =>
      localStorage.getItem("access_token"),
    )
    const apiUrl = process.env.VITE_API_URL ?? ""
    const res = await page.request.delete(`${apiUrl}/api/v1/users/me`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(res.ok()).toBeTruthy()

    await page.goto("/")
    await page.waitForURL("/login")
    await expect
      .poll(() => page.evaluate(() => localStorage.getItem("access_token")))
      .toBeNull()
  })

  test("User deleted mid-session is logged out on the next refetch", async ({
    page,
  }) => {
    const email = randomEmail()
    const password = randomPassword()
    await createUser({ email, password })
    await logInUser(page, email, password) // dashboard is open, user cached

    const token = await page.evaluate(() =>
      localStorage.getItem("access_token"),
    )
    const apiUrl = process.env.VITE_API_URL ?? ""
    const res = await page.request.delete(`${apiUrl}/api/v1/users/me`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(res.ok()).toBeTruthy()

    // React Query refetches stale queries when the tab becomes visible.
    await page.evaluate(() =>
      window.dispatchEvent(new Event("visibilitychange")),
    )
    await page.waitForURL("/login")
  })
})

test("Unreachable backend shows an error with Retry, not a degraded shell", async ({
  page,
}) => {
  // Superuser session from auth.setup.ts; simulate the API being down.
  await page.route("**/api/v1/users/me", (route) => route.abort("failed"))
  await page.goto("/")

  await expect(page.getByTestId("server-unavailable")).toBeVisible()
  await expect(page.getByText("Hi,")).not.toBeVisible()
  // The token survives a network failure: it is not the session's fault.
  expect(
    await page.evaluate(() => localStorage.getItem("access_token")),
  ).not.toBeNull()

  await page.unroute("**/api/v1/users/me")
  await page.getByRole("button", { name: "Retry" }).click()
  await expect(
    page.getByRole("heading", { name: "Matchday overview" }),
  ).toBeVisible()
})
