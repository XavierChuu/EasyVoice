// Cài đặt người dùng (renderer). Engine sẽ lưu bản chính thức trong settings.json ở thư mục dữ liệu (spec mục 6);
// ở đây lưu localStorage cho tới khi có engine.
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import type { DictEntry, NleFps } from '../api/types';

export type UiLang = 'vi' | 'en';
/** Khung hình của gói Premiere / After Effects: 16:9 1080p, dọc 9:16, vuông, 4K. */
export type NleFrame = '16x9' | '9x16' | '1x1' | '4k';

export interface SettingsState {
  lang: UiLang;
  firstRunDone: boolean;
  modelsDir: string;
  voicesDir: string;
  device: 'auto' | 'gpu' | 'cpu';
  ttsFormat: 'wav' | 'mp3' | 'flac';
  pauseMs: number;
  dict: DictEntry[];
  author: string;
  /** Phím tắt live: '1'..'9' → id giọng (giữ phím khi nói để đổi sang giọng đó). */
  rtHotkeys: Record<string, string>;
  /** Edit Audio: hút clip vào mép clip khác / đầu phát khi kéo. */
  editSnap: boolean;
  /** Edit Audio: tự kéo các clip trên cùng track lại sát nhau sau mỗi thao tác. */
  editCloseGaps: boolean;
  /** Xuất cho Premiere / After Effects: khung hình/giây và khung hình lần trước (dự án dựng thường giữ cố định). */
  nleFps: NleFps;
  nleFrame: NleFrame;
  set: (patch: Partial<Omit<SettingsState, 'set'>>) => void;
}

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      lang: 'vi',
      firstRunDone: false,
      modelsDir: '',
      voicesDir: '',
      device: 'auto',
      ttsFormat: 'wav',
      pauseMs: 250,
      dict: [],
      author: '',
      rtHotkeys: {},
      editSnap: true,
      editCloseGaps: false,
      nleFps: '30',
      nleFrame: '16x9',
      set: (patch) => set(patch),
    }),
    { name: 'ev.settings' },
  ),
);
