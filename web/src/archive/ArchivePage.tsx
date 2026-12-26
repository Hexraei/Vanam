import { Navigate, Route, Routes } from 'react-router-dom'
import { ArchiveList } from './ArchiveList'
import { Audit } from './Audit'
import { Empties } from './Empties'
import { Policy } from './Policy'
import './archive.css'

export function ArchivePage() {
  return (
    <Routes>
      <Route index element={<Empties />} />
      <Route path="list" element={<ArchiveList />} />
      <Route path="audit" element={<Audit />} />
      <Route path="policy" element={<Policy />} />
      <Route path="*" element={<Navigate to="/archive" replace />} />
    </Routes>
  )
}
