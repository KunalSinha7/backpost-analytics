import { FaGithub, FaInstagram, FaMedium, FaXTwitter } from "react-icons/fa6"

const socialLinks = [
  {
    icon: FaGithub,
    href: "https://github.com/KunalSinha7/backpost-analytics",
    label: "GitHub",
  },
  {
    icon: FaXTwitter,
    href: "https://x.com/TheBackpostBlog",
    label: "X",
  },
  {
    icon: FaMedium,
    href: "https://backpost.app/",
    label: "Medium",
  },
  {
    icon: FaInstagram,
    href: "https://www.instagram.com/thebackpostblog/",
    label: "Instagram",
  },
]

export function Footer() {
  const currentYear = new Date().getFullYear()

  return (
    <footer className="border-t border-border bg-background">
      <div className="mx-auto flex w-full max-w-7xl flex-col items-center justify-between gap-3 px-4 py-4 pb-12 sm:flex-row sm:px-6 sm:pb-6">
        <p className="text-muted-foreground text-sm">
          The Backpost - Analytics - {currentYear}
        </p>
        <div className="flex items-center gap-4">
          {socialLinks.map(({ icon: Icon, href, label }) => (
            <a
              key={label}
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={label}
              className="text-muted-foreground hover:text-foreground transition-colors"
            >
              <Icon className="h-4 w-4" />
            </a>
          ))}
        </div>
      </div>
    </footer>
  )
}
