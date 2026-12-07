import type { ReactNode } from "react";
import "./style.css";
export const metadata = { title: "Refyn · Project console", description: "Repository modernization job history" };
export default function Layout({children}:{children:ReactNode}) {
  return <html lang="en"><body>{children}</body></html>;
}
