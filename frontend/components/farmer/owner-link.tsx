"use client";

import Link from "next/link";
import { createContext, useContext } from "react";

const OtherFarmContext = createContext(false);

/** True around the data of a farm that the person can look at but not change. */
export const OtherFarm = OtherFarmContext.Provider;

/** A link to a page where the people of a farm change something. Anybody else reads `otherwise`, or nothing. */
export function OwnerLink({ href, otherwise = null, children }: { href: string; otherwise?: string | null; children: React.ReactNode }) {
  return useContext(OtherFarmContext) ? otherwise : <Link href={href}>{children}</Link>;
}
