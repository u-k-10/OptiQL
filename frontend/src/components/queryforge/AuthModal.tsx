import React, { useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";
import { useAuth } from "../../hooks/use-auth";
import { Loader2, Lock, Mail, UserPlus, LogIn } from "lucide-react";
import { toast } from "sonner";

interface AuthModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function AuthModal({ open, onOpenChange }: AuthModalProps) {
  const { login, register } = useAuth();
  const [tab, setTab] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) {
      setError("Please fill in both email and password.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      await login({ email, password });
      toast.success("Successfully signed in!");
      onOpenChange(false);
      setEmail("");
      setPassword("");
    } catch (err: any) {
      setError(err.message || "Failed to sign in. Please check your credentials.");
      toast.error(err.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) {
      setError("Please fill in both email and password.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      await register({ email, password });
      toast.success("Account created successfully!");
      onOpenChange(false);
      setEmail("");
      setPassword("");
    } catch (err: any) {
      setError(err.message || "Registration failed.");
      toast.error(err.message || "Registration failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md border-border bg-popover/95 p-6 backdrop-blur-xl">
        <DialogHeader>
          <DialogTitle className="text-xl font-semibold tracking-tight">
            OptiQL Studio Account
          </DialogTitle>
          <DialogDescription className="text-xs text-muted-foreground">
            Sign in or register to persist query history and access personalized optimization reports.
          </DialogDescription>
        </DialogHeader>

        {error && (
          <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive">
            {error}
          </div>
        )}

        <Tabs value={tab} onValueChange={(v) => { setTab(v as any); setError(null); }} className="mt-2">
          <TabsList className="grid w-full grid-cols-2 bg-secondary/80">
            <TabsTrigger value="login" className="text-xs">
              <LogIn className="mr-1.5 size-3.5" />
              Sign In
            </TabsTrigger>
            <TabsTrigger value="register" className="text-xs">
              <UserPlus className="mr-1.5 size-3.5" />
              Register
            </TabsTrigger>
          </TabsList>

          <form onSubmit={tab === "login" ? handleLogin : handleRegister} className="mt-4 space-y-4">
            <div>
              <label className="text-xs font-medium text-muted-foreground">Email address</label>
              <div className="relative mt-1">
                <Mail className="absolute left-3 top-2.5 size-4 text-muted-foreground" />
                <input
                  name="email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="developer@example.com"
                  required
                  className="w-full rounded-lg border border-border bg-secondary/40 py-2 pl-9 pr-3 text-sm outline-none transition-colors focus:border-primary"
                />
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-muted-foreground">
                {tab === "register" ? "Password (min 8 characters)" : "Password"}
              </label>
              <div className="relative mt-1">
                <Lock className="absolute left-3 top-2.5 size-4 text-muted-foreground" />
                <input
                  name="password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  minLength={tab === "register" ? 8 : 1}
                  className="w-full rounded-lg border border-border bg-secondary/40 py-2 pl-9 pr-3 text-sm outline-none transition-colors focus:border-primary"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-primary py-2.5 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {loading ? (
                <Loader2 className="size-4 animate-spin" />
              ) : tab === "login" ? (
                <LogIn className="size-4" />
              ) : (
                <UserPlus className="size-4" />
              )}
              {loading
                ? tab === "login"
                  ? "Signing in…"
                  : "Creating account…"
                : tab === "login"
                ? "Sign In"
                : "Create Account"}
            </button>
          </form>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
