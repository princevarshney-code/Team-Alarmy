import { useCallback, useEffect, useRef, useState } from "react";
import { api, getErrorMessage } from "../services/api";

export default function useApiQuery(endpoint, params = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const refreshKeyRef = useRef(refreshKey);
  const pendingReloadRef = useRef(null);
  refreshKeyRef.current = refreshKey;
  const paramsKey = JSON.stringify(params);
  const reload = useCallback(() => {
    if (pendingReloadRef.current) return pendingReloadRef.current.promise;

    let resolve;
    const promise = new Promise((resolvePromise) => {
      resolve = resolvePromise;
    });
    const targetKey = refreshKeyRef.current + 1;
    refreshKeyRef.current = targetKey;
    pendingReloadRef.current = { promise, resolve, targetKey };
    setRefreshKey(targetKey);
    return promise;
  }, []);

  useEffect(() => {
    let active = true;
    let requestResult = null;
    setLoading(true);
    setError("");
    api.get(endpoint, { params: JSON.parse(paramsKey) })
      .then(({ data: responseData }) => {
        if (active) {
          setData(responseData);
          requestResult = { data: responseData, error: "" };
        }
      })
      .catch((requestError) => {
        if (active) {
          const message = getErrorMessage(requestError);
          setError(message);
          requestResult = { data: null, error: message };
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
          const pendingReload = pendingReloadRef.current;
          if (pendingReload?.targetKey === refreshKey && requestResult) {
            pendingReload.resolve(requestResult);
            pendingReloadRef.current = null;
          }
        }
      });
    return () => {
      active = false;
    };
  }, [endpoint, paramsKey, refreshKey]);

  return { data, loading, error, reload };
}
