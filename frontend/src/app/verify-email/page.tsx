import type { Metadata } from "next";

import { VerifyEmail } from "@/components/account-recovery";

export const metadata: Metadata = { title: "Confirm your email address", referrer: "no-referrer" };

export default function Page() {
  return <VerifyEmail />;
}
