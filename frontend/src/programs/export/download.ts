// 내려받기: 파일 API 를 다른 API 와 같은 인증(Bearer)으로 부르고 받은 바이트를 브라우저 내려받기로 넘긴다.
import { failure, networkError, requestHeaders } from '../../shared/api';
import { saveBlob } from '../../shared/gantt/exportImage';

const FALLBACK = '내보내기.xlsx';

/** Content-Disposition 의 파일 이름: RFC 5987 filename*(UTF-8''…) 먼저, 없으면 filename="…", 그도 없으면 「내보내기.xlsx」. */
export function fileNameOf(header: string | null): string {
  const star = header?.match(/filename\*\s*=\s*UTF-8''([^;]+)/i)?.[1];
  if (star) {
    try {
      return decodeURIComponent(star.trim());
    } catch {
      // 깨진 % 글 — 아래로
    }
  }
  return header?.match(/filename\s*=\s*"([^"]+)"/i)?.[1] ?? FALLBACK;
}

/** 파일을 받아 저장한다. 미리보기와 내용이 달라져 409 export_stale 이면 받지 않고 'stale'. 다른 실패는 ApiError 로 던진다. */
export async function downloadFile(path: string, body: object): Promise<'ok' | 'stale'> {
  const init: RequestInit = { method: 'POST', body: JSON.stringify(body) };
  const { headers, token } = requestHeaders(init, true);
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers });
  } catch {
    throw networkError();
  }
  if (!res.ok) {
    const e = await failure(res, token);
    if (e.status === 409 && e.code === 'export_stale') return 'stale';
    throw e;
  }
  saveBlob(await res.blob(), fileNameOf(res.headers.get('Content-Disposition')));
  return 'ok';
}
