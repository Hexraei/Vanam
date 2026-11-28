import { Navigate, createBrowserRouter } from 'react-router'
import { Login } from '../pages/Login'
import { RequireSession, ReviewPlaceholder } from './RequireSession'
import { Shell } from './Shell'

export const router = createBrowserRouter([
  { path: '/login', element: <Login /> },
  {
    element: <RequireSession />,
    children: [{
      element: <Shell />,
      children: [
        { index: true, element: <Navigate to="/review" replace /> },
        { path: '/review', element: <ReviewPlaceholder /> },
        { path: '*', element: <Navigate to="/review" replace /> },
      ],
    }],
  },
])
