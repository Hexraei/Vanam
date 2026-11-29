import { Navigate, createBrowserRouter } from 'react-router'
import { Login } from '../pages/Login'
import { Queue } from '../pages/Queue'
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
        { path: '*', element: <Navigate to="/review" replace /> },
      ],
    }],
  },
])
