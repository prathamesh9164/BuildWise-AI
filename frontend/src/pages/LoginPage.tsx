import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Lock, UserPlus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";
import { AlertBanner } from "../components/shared/AlertBanner";
import { useAuth } from "../context/AuthContext";
import { apiClient } from "../services/apiClient";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address."),
  password: z.string().min(1, "Password is required."),
});

const registerSchema = z.object({
  full_name: z
    .string()
    .trim()
    .min(2, "Full name must be at least 2 characters.")
    .max(150, "Full name must be at most 150 characters."),
  email: z.string().trim().email("Enter a valid email address."),
  password: z
    .string()
    .min(12, "Password must be at least 12 characters.")
    .max(256, "Password must be at most 256 characters."),
});

type LoginFormValues = z.infer<typeof loginSchema>;
type RegisterFormValues = z.infer<typeof registerSchema>;

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const loginForm = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
  });

  const registerForm = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
  });

  const switchMode = (nextMode: "login" | "register") => {
    setMode(nextMode);
    setErrorMsg(null);
    if (nextMode === "register") {
      setSuccessMsg(null);
      registerForm.reset();
    }
  };

  const onLoginSubmit = async (values: LoginFormValues) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await login(values);
      navigate("/", { replace: true });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Login failed.");
    }
  };

  const onRegisterSubmit = async (values: RegisterFormValues) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await apiClient.register({
        email: values.email.trim(),
        full_name: values.full_name.trim(),
        password: values.password,
      });
      registerForm.reset();
      loginForm.setValue("email", values.email.trim());
      loginForm.setValue("password", "");
      setMode("login");
      setSuccessMsg(
        "Account created successfully. Please sign in with your credentials."
      );
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Account registration failed."
      );
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100 p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-lg bg-slate-900 p-2.5 text-white">
            {mode === "login" ? (
              <Lock className="h-5 w-5" />
            ) : (
              <UserPlus className="h-5 w-5" />
            )}
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-900">BuildWise AI</h1>
            <p className="text-xs text-slate-500">
              {mode === "login"
                ? "Sign in to Procurement Intelligence"
                : "Create a requester account"}
            </p>
          </div>
        </div>

        <div role="tablist" className="mb-5 grid grid-cols-2 rounded-lg bg-slate-100 p-1">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            onClick={() => switchMode("login")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
              mode === "login"
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            onClick={() => switchMode("register")}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
              mode === "register"
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            Create account
          </button>
        </div>

        {successMsg && (
          <div className="mb-4">
            <AlertBanner variant="success" title="Registration Complete">
              {successMsg}
            </AlertBanner>
          </div>
        )}

        {errorMsg && (
          <div className="mb-4">
            <AlertBanner
              variant="error"
              title={
                mode === "login"
                  ? "Authentication Failed"
                  : "Registration Failed"
              }
            >
              {errorMsg}
            </AlertBanner>
          </div>
        )}

        {mode === "login" ? (
          <form
            onSubmit={loginForm.handleSubmit(onLoginSubmit)}
            className="space-y-4"
            noValidate
          >
            <div>
              <label
                htmlFor="login_email"
                className="block text-xs font-medium text-slate-700"
              >
                Email Address
              </label>
              <input
                id="login_email"
                type="email"
                autoComplete="email"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
                {...loginForm.register("email")}
              />
              {loginForm.formState.errors.email && (
                <p className="mt-1 text-xs text-red-600">
                  {loginForm.formState.errors.email.message}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="login_password"
                className="block text-xs font-medium text-slate-700"
              >
                Password
              </label>
              <input
                id="login_password"
                type="password"
                autoComplete="current-password"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
                {...loginForm.register("password")}
              />
              {loginForm.formState.errors.password && (
                <p className="mt-1 text-xs text-red-600">
                  {loginForm.formState.errors.password.message}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={loginForm.formState.isSubmitting}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {loginForm.formState.isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Signing in...
                </>
              ) : (
                "Sign In"
              )}
            </button>
          </form>
        ) : (
          <form
            onSubmit={registerForm.handleSubmit(onRegisterSubmit)}
            className="space-y-4"
            noValidate
          >
            <div>
              <label
                htmlFor="register_full_name"
                className="block text-xs font-medium text-slate-700"
              >
                Full Name
              </label>
              <input
                id="register_full_name"
                type="text"
                autoComplete="name"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
                {...registerForm.register("full_name")}
              />
              {registerForm.formState.errors.full_name && (
                <p className="mt-1 text-xs text-red-600">
                  {registerForm.formState.errors.full_name.message}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="register_email"
                className="block text-xs font-medium text-slate-700"
              >
                Email Address
              </label>
              <input
                id="register_email"
                type="email"
                autoComplete="email"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
                {...registerForm.register("email")}
              />
              {registerForm.formState.errors.email && (
                <p className="mt-1 text-xs text-red-600">
                  {registerForm.formState.errors.email.message}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="register_password"
                className="block text-xs font-medium text-slate-700"
              >
                Password
              </label>
              <input
                id="register_password"
                type="password"
                autoComplete="new-password"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
                {...registerForm.register("password")}
              />
              <p className="mt-1 text-[11px] text-slate-500">
                Minimum 12 characters.
              </p>
              {registerForm.formState.errors.password && (
                <p className="mt-1 text-xs text-red-600">
                  {registerForm.formState.errors.password.message}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={registerForm.formState.isSubmitting}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {registerForm.formState.isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Creating account...
                </>
              ) : (
                "Create Account"
              )}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
