import { HardDriveDownload, ListChecks, type LucideIcon } from 'lucide-react'
import type { Role } from '../api/types'

/** Left-rail destinations; each role sees only the items listing it. */
interface RailItem { to: string, label: string, icon: LucideIcon, roles: Role[] }

const ALL: Role[] = ['ranger', 'protection', 'range_officer', 'admin']
export const RAIL: RailItem[] = [
  { to: '/review', label: 'nav_review', icon: ListChecks, roles: ALL },
  { to: '/cards', label: 'nav_cards', icon: HardDriveDownload,
    roles: ['range_officer', 'admin'] },
]
