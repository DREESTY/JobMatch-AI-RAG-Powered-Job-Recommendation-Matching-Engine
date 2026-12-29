import type { Metadata } from "next";

import { ResetPassword } from "@/components/account-recovery";

export const metadata: Metadata = { title: "Choose a new password", referrer: "no-referrer" };

export default function Page() {
  return <ResetPassword />;
}
