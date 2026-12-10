import { useState } from 'react';

const STITCH_LOGO_URL =
  'https://lh3.googleusercontent.com/aida/ALJJyrD-_S5MpOTB2YZr7ZDnoG_t2D8Wgza1lfRGFXkXx_vroOftgbckMAOSMTzC6jMuwT6U7iDPLlanzeKEb2mlndzamoaMn__kA2_f5RIwxgcmcHMBmwl59q5Ak8XtgJqmlZLOKAvXb85R9fKno-73Iv6Gk3n6iOiZaVRVFx-fNRjtFP0nTy388MHtkSdSDWWmoMNIExTiLD9DnD0L89McW8c0wl_cZMV7IKhVtS6n7aY-qccntLFJjEDEwVI';

export function UltronLogo({ sizeClass = 'w-8 h-8' }: { sizeClass?: string }) {
  const [failed, setFailed] = useState(false);

  return (
    <div
      className={`${sizeClass} rounded bg-dark-surface-container-high border border-dark-primary-container/50 flex items-center justify-center shrink-0 overflow-hidden`}
    >
      {!failed ? (
        <img
          src={STITCH_LOGO_URL}
          alt="ULTRON logo"
          referrerPolicy="no-referrer"
          className="w-full h-full object-cover"
          onError={() => setFailed(true)}
        />
      ) : (
        <svg viewBox="0 0 36 36" className="w-6 h-6" aria-hidden="true">
          <circle cx="18" cy="18" r="13" fill="none" stroke="#FF9E2C" strokeWidth="1.5" strokeDasharray="4 3" />
          <circle cx="18" cy="18" r="6.5" fill="#FF9E2C" />
          <circle cx="18" cy="18" r="3" fill="#FFF5C0" />
        </svg>
      )}
    </div>
  );
}
