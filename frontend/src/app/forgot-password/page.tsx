import type { Metadata } from "next";

import { ForgotPassword } from "@/components/account-recovery";

export const metadata: Metadata = { title: "Forgot password", referrer: "no-referrer" };

export default function Page() {
  return <ForgotPassword />;
}
