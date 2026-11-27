import { useEngine } from '../stores/engine';

/** Đã cài ít nhất một model cho nhóm việc này chưa (tts | asr | sep | spk | denoise | vc). Mock engine coi như có. */
export function useTaskReady(task: string): boolean {
  return useEngine((s) => (s.system ? s.system.models.some((m) => m.task === task && m.installed) : s.info.status === 'mock'));
}

/** Model tách nhạc nền (Mel-RoFormer hoặc Demucs) đã tải chưa. Dùng để bật/tắt ô "tách nhạc nền". */
export function useSeparatorReady(): boolean {
  return useTaskReady('sep');
}
