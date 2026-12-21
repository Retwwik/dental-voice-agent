import { NavLink } from 'react-router'

/** Links between the parts of a section. Each part has its own address. */
export function Tabs({ label, links }: { label: string; links: { to: string; text: string }[] }) {
  return (
    <nav aria-label={label} className="mb-5 flex gap-1 overflow-x-auto border-b border-line">
      {links.map((link) => (
        <NavLink
          key={link.to}
          to={link.to}
          end
          className="-mb-px flex min-h-11 shrink-0 items-center border-b-2 border-transparent px-3 text-sm font-semibold text-muted -outline-offset-2 hover:text-ink aria-[current=page]:border-accent aria-[current=page]:text-accent"
        >
          {link.text}
        </NavLink>
      ))}
    </nav>
  )
}
