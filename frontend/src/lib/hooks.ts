import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { Job } from "../api/types";

export function useHashRoute(): [string, URLSearchParams, (path: string, params?: URLSearchParams) => void] {
  const read = () => {
    const raw = window.location.hash.replace(/^#/, "") || "/search";
    const [path, search = ""] = raw.split("?");
    return { path, params: new URLSearchParams(search) };
  };
  const [state, setState] = useState(read);
  useEffect(() => {
    const onChange = () => setState(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const navigate = useCallback((path: string, params?: URLSearchParams) => {
    const suffix = params && params.toString() ? `?${params.toString()}` : "";
    window.location.hash = `${path}${suffix}`;
  }, []);
  return [state.path, state.params, navigate];
}

// раз в 600 мс спрашиваем у сервера статус фоновой задачи, пока она не завершится
export function useJob(onFinish?: (job: Job) => void) {
  const [job, setJob] = useState<Job | null>(null);
  const finishRef = useRef(onFinish);
  finishRef.current = onFinish;

  useEffect(() => {
    if (!job || job.status !== "running") return;
    const timer = window.setTimeout(async () => {
      try {
        const next = await api.job(job.id);
        setJob(next);
        if (next.status !== "running") finishRef.current?.(next);
      } catch (error) {
        setJob({ ...job, status: "failed", error: (error as Error).message });
      }
    }, 600);
    return () => window.clearTimeout(timer);
  }, [job]);

  return { job, start: setJob, running: job?.status === "running" };
}

export function useDebounced<T>(value: T, delay = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}
