import type { ComponentProps } from "react";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function Button({ className, variant = "default", type = "button", ...props }: ComponentProps<"button"> & { variant?: "default" | "outline" }) {
  return <button type={type} data-slot="button"
    className={twMerge(clsx("inline-flex items-center justify-center gap-2 rounded-md font-medium disabled:pointer-events-none", variant === "default" && "primary", className))}
    {...props}/>;
}
