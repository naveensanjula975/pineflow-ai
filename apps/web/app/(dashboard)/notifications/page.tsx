import type { Metadata } from "next";
import { Notifications } from "@/features/settings/settings";

export const metadata: Metadata = { title: "Notifications" };

export default function Page() {
  return <Notifications />;
}
