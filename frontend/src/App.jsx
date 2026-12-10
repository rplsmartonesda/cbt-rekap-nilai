import { useCallback, useEffect, useRef, useState } from "react";
import { Lock, LogOut, PauseCircle, Unlock } from "lucide-react";
import BrandHeader from "./components/BrandHeader";
import WorkspaceSidebar from "./components/WorkspaceSidebar";
import NavPillBar from "./components/NavPillBar";
import MobileBottomNav from "./components/MobileBottomNav";
import ToastBanner from "./components/ToastBanner";
import ConfirmModal from "./components/ConfirmModal";
import CreateSessionModal from "./components/CreateSessionModal";
import LanPinGate from "./components/LanPinGate";
import UploadMergePage from "./pages/UploadMergePage";
import RecapPage from "./pages/RecapPage";
import ExportHistoryPage from "./pages/ExportHistoryPage";
import SettingsPage from "./pages/SettingsPage";
import {
  activateSession,
  checkForUpdates,
  confirmCloseDesktopApp,
  deactivateSession,
  getDisplayPreferences,
  getLanClientStatus,
  getLanConfig,
  getSessionOverview,
  getSystemInfo,
  listSessions,
  lockSession,
  logoutLanSession,
  unlockSession,
} from "./lib/api";
import { DEFAULT_DISPLAY_PREFS } from "./lib/colors";

export default function App() {
  const [systemInfo, setSystemInfo] = useState(null);
  const [displayPrefs, setDisplayPrefs] = useState(DEFAULT_DISPLAY_PREFS);
  const [sessions, setSessions] = useState([]);
  const [activeSession, setActiveSession] = useState(null);
  const [overview, setOverview] = useState(null);
  // 3 daily workflow tabs ("upload" | "recap" | "export") + unified "settings"
  const [activeTab, setActiveTab] = useState("upload");
  const [settingsSection, setSettingsSection] = useState("sessions"); // "sessions" | "conversion" | "lan" | "app"
  const [booting, setBooting] = useState(true);
  const [dataVersion, setDataVersion] = useState(0);
  const [uploadDraftCount, setUploadDraftCount] = useState(0);

  const [updateInfo, setUpdateInfo] = useState(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  // LAN Access state (Host vs LAN Browser/Tablet)
  const [lanChecked, setLanChecked] = useState(false);
  const [lanClient, setLanClient] = useState({
    is_lan_client: false,
    pin_required: false,
    authenticated: true,
  });
  const [lanPinNotice, setLanPinNotice] = useState("");
  const [lanRunning, setLanRunning] = useState(false);

  const [closeModalOpen, setCloseModalOpen] = useState(false);
  const [closingApp, setClosingApp] = useState(false);

  const [deactivateTarget, setDeactivateTarget] = useState(null);
  const [deactivating, setDeactivating] = useState(false);

  const [createSessionOpen, setCreateSessionOpen] = useState(false);

  const [lockTarget, setLockTarget] = useState(null); // { session, action: "lock" | "unlock" }
  const [locking, setLocking] = useState(false);

  const [toast, setToast] = useState(null);
  const toastTimer = useRef(null);

  const notify = useCallback((nextToast) => {
    clearTimeout(toastTimer.current);
    setToast(nextToast);
    const durationMs = Math.min(14000, Math.max(6000, 5000 + (nextToast.message?.length || 0) * 45));
    toastTimer.current = setTimeout(() => setToast(null), durationMs);
  }, []);

  useEffect(() => () => clearTimeout(toastTimer.current), []);

  // Prevent accidental file-drop outside a dropzone from navigating the WebView away
  useEffect(() => {
    const preventNav = (e) => {
      e.preventDefault();
    };
    window.addEventListener("dragover", preventNav);
    window.addEventListener("drop", preventNav);
    return () => {
      window.removeEventListener("dragover", preventNav);
      window.removeEventListener("drop", preventNav);
    };
  }, []);

  // Register custom close confirmation callback invoked by PyWebView on window X click
  useEffect(() => {
    window.__CBT_REQUEST_CLOSE__ = () => {
      setCloseModalOpen(true);
    };
    return () => {
      delete window.__CBT_REQUEST_CLOSE__;
    };
  }, []);

  const handleConfirmCloseApp = useCallback(async () => {
    setClosingApp(true);
    const closed = await confirmCloseDesktopApp();
    if (!closed) {
      // Fallback if running inside a regular browser tab
      setClosingApp(false);
      setCloseModalOpen(false);
      window.close();
    }
  }, []);

  const refreshAll = useCallback(
    async (preferredSessionId = null) => {
      try {
        const [sys, sessList, prefs] = await Promise.all([
          getSystemInfo(),
          listSessions(),
          getDisplayPreferences().catch(() => DEFAULT_DISPLAY_PREFS),
        ]);
        setSystemInfo(sys);
        setSessions(sessList);
        if (prefs) setDisplayPrefs(prefs);

        let chosen = null;
        if (preferredSessionId) {
          chosen = sessList.find((s) => s.id === preferredSessionId) || null;
        }
        if (!chosen) {
          chosen = sessList.find((s) => s.is_active) || null;
        }
        setActiveSession(chosen);

        if (chosen) {
          const ov = await getSessionOverview(chosen.id);
          setOverview(ov);
        } else {
          setOverview(null);
          // Smart Default View: direct to Settings -> Sesi, Master & Mapel when no active session
          setSettingsSection("sessions");
          setActiveTab("settings");
        }
        setDataVersion((v) => v + 1);
      } catch (err) {
        notify({
          tone: "error",
          title: "Gagal memuat data lokal",
          message: err.message,
        });
      } finally {
        setBooting(false);
      }
    },
    [notify],
  );

  // Boot sequence: verify LAN client status first before loading protected session APIs
  useEffect(() => {
    let cancelled = false;
    getLanClientStatus()
      .then((status) => {
        if (cancelled) return;
        setLanClient(status);
        setLanChecked(true);
        const needsPin = Boolean(
          status?.is_lan_client && status?.pin_required && !status?.authenticated,
        );
        if (needsPin) {
          setBooting(false);
        } else {
          refreshAll();
          if (!status?.is_lan_client) {
            getLanConfig()
              .then((cfg) => {
                if (!cancelled) setLanRunning(Boolean(cfg?.running));
              })
              .catch(() => {});
          }
        }
      })
      .catch(() => {
        if (cancelled) return;
        setLanChecked(true);
        refreshAll();
      });
    return () => {
      cancelled = true;
    };
  }, [refreshAll]);

  // Listen for 401 LAN_PIN_REQUIRED (e.g. when server proctor changes PIN while tablet is open)
  useEffect(() => {
    const onPinRequired = () => {
      setLanClient((prev) => ({
        ...prev,
        is_lan_client: true,
        pin_required: true,
        authenticated: false,
      }));
      setLanPinNotice(
        "PIN akses LAN telah diubah di komputer server atau sesi telah kedaluwarsa. Masukkan PIN terbaru.",
      );
    };
    window.addEventListener("cbt:lan-pin-required", onPinRequired);
    return () => window.removeEventListener("cbt:lan-pin-required", onPinRequired);
  }, []);

  const handleLanAuthenticated = useCallback(async () => {
    setLanPinNotice("");
    setLanClient((prev) => ({ ...prev, authenticated: true }));
    setBooting(true);
    await refreshAll();
  }, [refreshAll]);

  const handleLanLogout = useCallback(async () => {
    try {
      await logoutLanSession();
    } catch {
      // ignore error and force back to PIN gate
    }
    setLanPinNotice("Sesi browser LAN telah dikunci. Masukkan PIN untuk masuk kembali.");
    setLanClient((prev) => ({ ...prev, authenticated: false }));
  }, []);

  // Silent background update check on startup (Desktop Host only; never interrupts offline usage)
  useEffect(() => {
    if (!lanChecked || lanClient?.is_lan_client) return;
    let cancelled = false;
    checkForUpdates()
      .then((info) => {
        if (!cancelled) setUpdateInfo(info);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [lanChecked, lanClient?.is_lan_client]);

  const handleCheckUpdateNow = useCallback(async () => {
    setCheckingUpdate(true);
    try {
      const info = await checkForUpdates();
      setUpdateInfo(info);
    } catch (err) {
      notify({
        tone: "warning",
        title: "Cek pembaruan tidak berhasil",
        message: err.message,
      });
    } finally {
      setCheckingUpdate(false);
    }
  }, [notify]);

  const handleSelectSession = async (sessionId) => {
    try {
      await activateSession(sessionId);
      await refreshAll(sessionId);
      notify({ tone: "info", title: "Sesi ujian aktif diganti" });
    } catch (err) {
      notify({ tone: "error", title: "Gagal mengganti sesi", message: err.message });
    }
  };

  const handleConfirmDeactivateSession = async () => {
    if (!deactivateTarget || deactivating) return;
    setDeactivating(true);
    try {
      await deactivateSession(deactivateTarget.id);
      const closedName = deactivateTarget.name;
      setDeactivateTarget(null);
      await refreshAll();
      notify({
        tone: "info",
        title: "Sesi aktif ditutup",
        message: `"${closedName}" dilepas sementara. Data tetap aman dan dapat dibuka lagi kapan saja.`,
      });
    } catch (err) {
      notify({ tone: "error", title: "Gagal menutup sesi aktif", message: err.message });
    } finally {
      setDeactivating(false);
    }
  };

  const handleRequestLockToggle = useCallback((session, action) => {
    setLockTarget({ session, action });
  }, []);

  const handleConfirmLockToggle = async () => {
    if (!lockTarget || locking) return;
    setLocking(true);
    const { session, action } = lockTarget;
    try {
      if (action === "lock") {
        await lockSession(session.id);
        notify({
          tone: "success",
          title: "Sesi selesai & dikunci (Read-Only)",
          message: `"${session.name}" kini aman sebagai arsip. Rekap, Riwayat, dan Export Excel tetap dapat diakses.`,
        });
      } else {
        await unlockSession(session.id);
        notify({
          tone: "info",
          title: "Kunci sesi dibuka kembali",
          message: `"${session.name}" kini dapat diubah atau menerima upload susulan.`,
        });
      }
      setLockTarget(null);
      await refreshAll(activeSession?.id || session.id);
    } catch (err) {
      notify({
        tone: "error",
        title: action === "lock" ? "Gagal mengunci sesi" : "Gagal membuka kunci sesi",
        message: err.message,
      });
    } finally {
      setLocking(false);
    }
  };

  const openSettings = useCallback(
    (targetSection = null) => {
      if (targetSection) {
        setSettingsSection(targetSection);
      } else if (!activeSession) {
        setSettingsSection("sessions");
      }
      setActiveTab("settings");
      window.scrollTo({ top: 0, behavior: "instant" });
    },
    [activeSession],
  );

  const handleChangeTab = useCallback(
    (nextTab) => {
      if (nextTab === "sessions") {
        openSettings("sessions");
        return;
      }
      if (nextTab === "conversions") {
        openSettings("conversion");
        return;
      }
      if (nextTab === "settings") {
        openSettings();
        return;
      }
      setActiveTab(nextTab);
      window.scrollTo({ top: 0, behavior: "instant" });
    },
    [openSettings],
  );

  const isLanClient = Boolean(lanClient?.is_lan_client);
  const hasUpdate = !isLanClient && Boolean(updateInfo?.update_available);
  const isLanActive = isLanClient || Boolean(lanRunning);

  const navBadges = {
    upload: uploadDraftCount > 0 ? `${uploadDraftCount} draft` : 0,
    recap: activeSession?.student_count || 0,
    export: overview?.batches_count || 0,
  };

  const needsLanPin =
    lanChecked &&
    Boolean(lanClient?.is_lan_client && lanClient?.pin_required && !lanClient?.authenticated);

  if (needsLanPin) {
    return (
      <LanPinGate
        notice={lanPinNotice}
        onAuthenticated={handleLanAuthenticated}
      />
    );
  }

  return (
    <div className="min-h-[100dvh] w-full overflow-x-clip bg-school-paper text-school-navy flex flex-col font-sans selection:bg-school-yellow selection:text-school-navy">
      <div className="flex min-h-[100dvh] w-full flex-1">
        <WorkspaceSidebar
          activeTab={activeTab}
          activeSession={activeSession}
          badges={navBadges}
          hasUpdate={hasUpdate}
          onChange={handleChangeTab}
          onOpenCreateSession={() => setCreateSessionOpen(true)}
        />
        <div className="flex min-w-0 flex-1 flex-col">
      <BrandHeader
        sessions={sessions}
        activeSession={activeSession}
        activeTab={activeTab}
        updateInfo={updateInfo}
        lanClient={lanClient}
        lanRunning={lanRunning}
        onSelectSession={handleSelectSession}
        onRequestLockToggle={handleRequestLockToggle}
        onRequestDeactivate={(s) => setDeactivateTarget(s)}
        onOpenCreateSession={() => setCreateSessionOpen(true)}
        onOpenSettings={openSettings}
      />

      <NavPillBar
        activeTab={activeTab}
        onChange={handleChangeTab}
        onOpenSettings={openSettings}
        badges={navBadges}
        disabled={!activeSession}
        activeSession={activeSession}
      />

      <main className="flex-1 w-full max-w-[1240px] px-4 py-6 mx-auto sm:px-6 lg:px-8 lg:py-8 xl:px-10">
        {booting ? (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <span className="w-10 h-10 border-[3px] rounded-full border-school-line border-t-school-navy animate-spin" />
            <p className="mt-4 text-sm font-extrabold text-school-navy">
              Menyiapkan CBT Rekap Nilai...
            </p>
          </div>
        ) : (
          <>
            <div className={activeTab === "upload" ? "" : "hidden"}>
              <UploadMergePage
                activeSession={activeSession}
                isActive={activeTab === "upload"}
                dataVersion={dataVersion}
                onDraftChange={setUploadDraftCount}
                onRefreshAll={refreshAll}
                onUnlockSession={(s) => handleRequestLockToggle(s, "unlock")}
                onNotify={notify}
                onGoToTab={handleChangeTab}
              />
            </div>

            <div className={activeTab === "recap" ? "" : "hidden"}>
              <RecapPage
                activeSession={activeSession}
                overview={overview}
                displayPrefs={displayPrefs}
                isActive={activeTab === "recap"}
                dataVersion={dataVersion}
                onRefreshAll={refreshAll}
                onUnlockSession={(s) => handleRequestLockToggle(s, "unlock")}
                onGoToConversion={() => openSettings("conversion")}
                onGoToDisplaySettings={() => openSettings("display")}
                onNotify={notify}
              />
            </div>

            <div className={activeTab === "export" ? "" : "hidden"}>
              <ExportHistoryPage
                activeSession={activeSession}
                displayPrefs={displayPrefs}
                isActive={activeTab === "export"}
                dataVersion={dataVersion}
                onRefreshAll={refreshAll}
                onUnlockSession={(s) => handleRequestLockToggle(s, "unlock")}
                onGoToConversion={() => openSettings("conversion")}
                onGoToDisplaySettings={() => openSettings("display")}
                onNotify={notify}
              />
            </div>

            <div className={activeTab === "settings" ? "" : "hidden"}>
              <SettingsPage
                section={settingsSection}
                onChangeSection={(nextSection) => {
                  setSettingsSection(nextSection);
                  window.scrollTo({ top: 0, behavior: "instant" });
                }}
                isActive={activeTab === "settings"}
                dataVersion={dataVersion}
                sessions={sessions}
                activeSession={activeSession}
                overview={overview}
                systemInfo={systemInfo}
                displayPrefs={displayPrefs}
                updateInfo={updateInfo}
                checkingUpdate={checkingUpdate}
                lanClient={lanClient}
                lanRunning={lanRunning}
                onRefreshAll={refreshAll}
                onOpenCreateSession={() => setCreateSessionOpen(true)}
                onRequestLockToggle={handleRequestLockToggle}
                onDisplayPrefsChange={setDisplayPrefs}
                onLanStatusChange={(cfg) => setLanRunning(Boolean(cfg?.running))}
                onLanLogout={handleLanLogout}
                onCheckUpdateNow={handleCheckUpdateNow}
                onNotify={notify}
                onGoToTab={handleChangeTab}
              />
            </div>
          </>
        )}
      </main>

      <footer className="w-full max-w-[1240px] px-4 pt-4 pb-24 md:pb-8 mx-auto sm:px-6 lg:px-8 xl:px-10 shrink-0">
        <div className="flex flex-wrap items-center justify-between gap-2 pt-4 text-xs border-t border-school-line text-school-muted">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-bold text-school-navy">© SMK Antartika 1 Sidoarjo</span>
            <span aria-hidden className="w-1 h-1 rounded-full bg-school-line" />
            <span>CBT Rekap Nilai Desktop (100% Offline)</span>
            <span aria-hidden className="w-1 h-1 rounded-full bg-school-line" />
            <span>Powered by SmartOne</span>
          </div>
          <button
            type="button"
            onClick={() => openSettings("app")}
            className="font-mono text-[11px] hover:text-school-navy underline-offset-2 hover:underline transition-colors"
          >
            v{systemInfo?.app_version || "0.1.0"}
          </button>
        </div>
      </footer>
        </div>
      </div>

      <MobileBottomNav
        activeTab={activeTab}
        onChange={handleChangeTab}
        disabled={!activeSession}
        uploadDraftCount={uploadDraftCount}
        hasUpdate={hasUpdate}
        isLanActive={isLanActive}
      />

      <ConfirmModal
        open={Boolean(lockTarget)}
        title={
          lockTarget?.action === "lock"
            ? `Selesaikan & Kunci "${lockTarget?.session?.name || ""}"?`
            : `Buka Kunci "${lockTarget?.session?.name || ""}"?`
        }
        description={
          lockTarget?.action === "lock"
            ? "Sesi akan diubah ke mode Arsip Read-Only sehingga terlindungi dari upload, edit manual, maupun penghapusan tidak sengaja."
            : "Sesi akan kembali dapat diedit, menerima upload susulan, atau diubah aturan konversinya."
        }
        consequences={
          lockTarget?.action === "lock"
            ? [
                "Upload CBT, Import Master, edit nilai, ubah aturan konversi, Undo, dan hapus sesi akan dikunci",
                "Tabel Rekap, Riwayat Audit, dan Export Excel (.xlsx) tetap dapat diakses 100%",
                "Kunci dapat dibuka kembali kapan saja jika ada revisi darurat",
              ]
            : [
                "Seluruh fitur upload, edit manual, pengaturan konversi, dan Undo akan aktif kembali",
                "Sebaiknya kunci kembali sesi setelah revisi selesai dilakukan",
              ]
        }
        confirmLabel={lockTarget?.action === "lock" ? "Selesaikan & Kunci" : "Buka Kunci"}
        cancelLabel="Batal"
        tone="warning"
        icon={lockTarget?.action === "lock" ? Lock : Unlock}
        busy={locking}
        onClose={() => setLockTarget(null)}
        onConfirm={handleConfirmLockToggle}
      />

      <CreateSessionModal
        open={createSessionOpen}
        onClose={() => setCreateSessionOpen(false)}
        onCreated={async (created, wasActivated) => {
          await refreshAll(wasActivated ? created.id : activeSession?.id || null);
        }}
        onNotify={notify}
      />

      <ConfirmModal
        open={Boolean(deactivateTarget)}
        title={`Tutup Sesi Aktif "${deactivateTarget?.name || ""}"?`}
        description='Sesi ini hanya dilepas dari tampilan aktif sementara. Untuk menandai ujian sudah final (mode arsip Read-Only), gunakan "Selesaikan & Kunci Sesi".'
        consequences={[
          "Seluruh data siswa, nilai, konversi, dan snapshot TETAP AMAN tersimpan",
          "Sesi dapat diaktifkan kembali kapan saja dari Daftar Sesi Tersimpan",
          "Tab Upload, Rekap, dan Export nonaktif sementara sampai ada sesi aktif",
        ]}
        confirmLabel="Tutup Sesi Aktif"
        cancelLabel="Batal"
        tone="warning"
        icon={PauseCircle}
        busy={deactivating}
        onClose={() => setDeactivateTarget(null)}
        onConfirm={handleConfirmDeactivateSession}
      />

      <ConfirmModal
        open={closeModalOpen}
        title="Keluar dari CBT Rekap Nilai?"
        description="Pastikan proses upload, merge, atau export Excel sudah selesai sebelum menutup aplikasi."
        consequences={[
          ...(uploadDraftCount > 0
            ? [
                `Masih ada ${uploadDraftCount} file CBT di tab Upload CBT (mode preview) yang BELUM disimpan ke database`,
              ]
            : []),
          "Seluruh data sesi, nilai, dan aturan konversi yang sudah disimpan tersimpan otomatis di database lokal",
          "Anda dapat membuka aplikasi lagi kapan saja tanpa upload ulang",
        ]}
        confirmLabel="Ya, Keluar"
        cancelLabel="Tetap di Aplikasi"
        tone="danger"
        icon={LogOut}
        busy={closingApp}
        onClose={() => setCloseModalOpen(false)}
        onConfirm={handleConfirmCloseApp}
      />

      <ToastBanner toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
