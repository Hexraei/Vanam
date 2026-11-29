import { Navigate, createBrowserRouter } from 'react-router'
import { Cards } from '../pages/Cards'
import { Login } from '../pages/Login'
import { Queue } from '../pages/Queue'
import { Triage } from '../pages/Triage'
import { ReviewPage } from '../review/ReviewPage'
import { RequireSession } from './RequireSession'
import { Shell } from './Shell'

export const router = createBrowserRouter([
  { path: '/login', element: <Login /> },
  {
    element: <RequireSession />,
    children: [{
      element: <Shell />,
      children: [
        { index: true, element: <Navigate to="/review" replace /> },
        { path: '/review', element: <Queue /> },
        { path: '/review/:id', element: <ReviewPage /> },
        { path: '/triage', element: <Triage /> },
        { path: '/cards', element: <Cards /> },
        { path: '*', element: <Navigate to="/review" replace /> },
      ],
    }],
  },
])
