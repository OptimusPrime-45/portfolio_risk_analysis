import { redirect } from "next/navigation";
import { LOGIN_PATH, homePathFor } from "@/config/routes";
import { getSessionUser } from "@/lib/auth";

/**
 * Entry point: send each role to its own home.
 * Advisor → the action queue. Admin → the firm overview. Signed out → login.
 */
export default async function RootPage() {
  const user = await getSessionUser();
  redirect(user ? homePathFor(user.role) : LOGIN_PATH);
}
