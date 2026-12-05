import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./contexts/AuthContext";
import RouteFallback from "./components/layout/RouteFallback";

// Route-level code splitting: each page is its own chunk, so a signed-out visitor downloads the
// landing page only, and the markdown/maths and spreadsheet code loads with the pages that use it.
const LandingPage = lazy(() => import("./pages/LandingPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const ChatPage = lazy(() => import("./pages/ChatPage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const CoursesPage = lazy(() => import("./pages/CoursesPage"));
const SchedulePage = lazy(() => import("./pages/SchedulePage"));
const CourseReviewPolicyPage = lazy(() => import("./pages/CourseReviewPolicyPage"));
const DevPage = lazy(() => import("./pages/DevPage"));

function RequireAuth({ children }: { children: JSX.Element }) {
  const { isAuthenticated } = useAuth();
  // First-time visitors meet the product before a password field.
  if (!isAuthenticated) return <Navigate to="/welcome" replace />;
  return children;
}

function RedirectIfAuthed({ children }: { children: JSX.Element }) {
  const { isAuthenticated } = useAuth();
  if (isAuthenticated) return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route
          path="/login"
          element={
            <RedirectIfAuthed>
              <LoginPage />
            </RedirectIfAuthed>
          }
        />
        <Route
          path="/welcome"
          element={
            <RedirectIfAuthed>
              <LandingPage />
            </RedirectIfAuthed>
          }
        />
        <Route path="/signup" element={<Navigate to="/login" replace />} />
        <Route
          path="/dev"
          element={
            <RequireAuth>
              <DevPage />
            </RequireAuth>
          }
        />
        <Route path="/course-review-policy" element={<CourseReviewPolicyPage />} />
        <Route
          path="/"
          element={
            <RequireAuth>
              <ChatPage />
            </RequireAuth>
          }
        />
        <Route
          path="/profile"
          element={
            <RequireAuth>
              <ProfilePage />
            </RequireAuth>
          }
        />
        <Route
          path="/courses"
          element={
            <RequireAuth>
              <CoursesPage />
            </RequireAuth>
          }
        />
        <Route
          path="/schedule"
          element={
            <RequireAuth>
              <SchedulePage />
            </RequireAuth>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
