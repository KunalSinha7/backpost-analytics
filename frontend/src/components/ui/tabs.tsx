import * as React from "react"
import * as TabsPrimitive from "@radix-ui/react-tabs"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

type TabsVariant = "underline" | "segmented"

const TabsVariantContext = React.createContext<TabsVariant>("underline")

const tabsListVariants = cva("", {
  variants: {
    variant: {
      underline:
        "inline-flex items-center gap-6 border-b border-border bg-transparent p-0 h-auto w-fit rounded-none",
      segmented:
        "inline-flex h-8 w-fit items-center overflow-hidden rounded-sm border border-input bg-card p-0",
    },
  },
  defaultVariants: {
    variant: "underline",
  },
})

const tabsTriggerVariants = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:outline-ring focus-visible:ring-[3px] focus-visible:outline-1 disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        underline:
          "-mb-px border-b-2 border-transparent px-0 py-2.5 text-sm font-medium text-muted-foreground hover:text-foreground data-[state=active]:border-foreground data-[state=active]:text-foreground data-[state=active]:font-semibold rounded-none bg-transparent shadow-none transition-colors",
        segmented:
          "h-full px-3 text-xs font-medium text-muted-foreground border-r border-border last:border-r-0 rounded-none data-[state=active]:bg-foreground data-[state=active]:text-background hover:text-foreground transition-colors",
      },
    },
    defaultVariants: {
      variant: "underline",
    },
  }
)

function Tabs({
  className,
  variant = "underline",
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Root> &
  VariantProps<typeof tabsListVariants>) {
  const resolvedVariant: TabsVariant = variant ?? "underline"
  return (
    <TabsVariantContext.Provider value={resolvedVariant}>
      <TabsPrimitive.Root
        data-slot="tabs"
        data-variant={resolvedVariant}
        className={cn("flex flex-col gap-2", className)}
        {...props}
      />
    </TabsVariantContext.Provider>
  )
}

function TabsList({
  className,
  variant,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.List> &
  VariantProps<typeof tabsListVariants>) {
  const contextVariant = React.useContext(TabsVariantContext)
  const resolvedVariant: TabsVariant = variant ?? contextVariant

  return (
    <TabsVariantContext.Provider value={resolvedVariant}>
      <TabsPrimitive.List
        data-slot="tabs-list"
        data-variant={resolvedVariant}
        className={cn(
          tabsListVariants({ variant: resolvedVariant }),
          className
        )}
        {...props}
      />
    </TabsVariantContext.Provider>
  )
}

function TabsTrigger({
  className,
  variant,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Trigger> &
  VariantProps<typeof tabsTriggerVariants>) {
  const contextVariant = React.useContext(TabsVariantContext)
  const resolvedVariant: TabsVariant = variant ?? contextVariant

  return (
    <TabsPrimitive.Trigger
      data-slot="tabs-trigger"
      data-variant={resolvedVariant}
      className={cn(
        tabsTriggerVariants({ variant: resolvedVariant }),
        className
      )}
      {...props}
    />
  )
}

function TabsContent({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Content>) {
  return (
    <TabsPrimitive.Content
      data-slot="tabs-content"
      className={cn("flex-1 outline-none", className)}
      {...props}
    />
  )
}

export { Tabs, TabsList, TabsTrigger, TabsContent }
