import { useEffect, useRef, useState } from "react";

// A sleep timer follows wall time, including pauses and background time.
export function useSleepTimer(onExpire: () => void) {
  const [minutes, setMinutes] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const deadline = useRef(0);
  const expire = useRef(onExpire);
  expire.current = onExpire;
  function set(n: number) {
    deadline.current = n ? Date.now() + n * 60000 : 0;
    setRemaining(n * 60);
    setMinutes(n);
  }
  useEffect(() => {
    if (!minutes) return;
    let timeout: number;
    const tick = () => {
      window.clearTimeout(timeout);
      if (!deadline.current) return;
      const left = deadline.current - Date.now();
      if (left <= 0) {
        set(0);
        expire.current();
        return;
      }
      setRemaining(Math.ceil(left / 1000));
      timeout = window.setTimeout(tick, left % 1000 || 1000);
    };
    tick();
    document.addEventListener("visibilitychange", tick);
    window.addEventListener("pageshow", tick);
    return () => {
      window.clearTimeout(timeout);
      document.removeEventListener("visibilitychange", tick);
      window.removeEventListener("pageshow", tick);
    };
  }, [minutes]);
  return { minutes, remaining, set };
}
