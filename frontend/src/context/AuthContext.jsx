
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  fetchCurrentUser,
  loginUser,
  logoutUser,
  registerUser,
} from "../api/auth";

import {
  getToken,
  setToken,
} from "../api/client";

const AuthContext = createContext(null);

const VALID_ROLES = new Set([
  "admin",
  "user",
]);

function validateUser(user) {
  if (
    !user ||
    typeof user.user_id !== "string" ||
    !user.user_id ||
    !VALID_ROLES.has(user.role) ||
    user.is_active === false
  ) {
    throw new Error(
      "Your account is not authorized. Please contact an administrator."
    );
  }

  return user;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const generation = useRef(0);

  useEffect(() => {
    let active = true;
    const currentGeneration = generation.current;

    async function restoreSession() {
      try {
        if (!getToken()) {
          return;
        }

        const profile = validateUser(
          await fetchCurrentUser()
        );

        if (
          active &&
          generation.current === currentGeneration
        ) {
          setUser(profile);
        }
      } catch {
        if (
          active &&
          generation.current === currentGeneration
        ) {
          setToken(null);
          setUser(null);
        }
      } finally {
        if (active && generation.current === currentGeneration) {
          setLoading(false);
        }
      }
    }

    restoreSession();

    return () => {
      active = false;
    };
  }, []);

  async function authenticate(action, payload) {
    const requestGeneration = ++generation.current;
    setToken(null);
    setUser(null);

    try {
      const data = await action(payload);

      const profile = validateUser(data.user);

      if (
        requestGeneration !== generation.current
      ) {
        throw new Error(
          "Authentication request was superseded."
        );
      }

      if (typeof data.access_token !== "string" || !data.access_token) {
        throw new Error("Authentication response did not contain a valid session.");
      }

      setToken(data.access_token);
      setUser(profile);

      return profile;
    } catch (error) {
      if (
        requestGeneration === generation.current
      ) {
        setToken(null);
        setUser(null);
      }

      throw error;
    } finally {
      if (requestGeneration === generation.current) {
        setLoading(false);
      }
    }
  }

  async function login(credentials) {
    return authenticate(
      loginUser,
      credentials
    );
  }

  async function register(payload) {
    return authenticate(
      registerUser,
      payload
    );
  }

  function logout() {
    generation.current += 1;

    try {
      logoutUser();
    } finally {
      setToken(null);
      setUser(null);
      setLoading(false);
    }
  }

  const isAdmin = user?.role === "admin";
  const isUser = user?.role === "user";

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isAdmin,
        isUser,
        isAuthenticated: Boolean(user),

        // Temporary compatibility for existing pages.
        isReviewer: isAdmin,
        isSenior: isAdmin,

        login,
        register,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error(
      "useAuth must be used inside AuthProvider"
    );
  }

  return context;
}
