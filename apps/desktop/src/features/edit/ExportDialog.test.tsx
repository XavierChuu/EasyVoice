import { act, cleanup, fireEvent, render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import i18n from '../../i18n';
import type { EditOp, EditOpResult } from '../../api/types';
import { useEdit } from '../../stores/edit';
import { useSettings } from '../../stores/settings';
import { ExportDialog } from './dialogs';

afterEach(() => {
  cleanup();
  delete (window as { easyvoice?: unknown }).easyvoice;
});

async function setup(pickFolder: () => Promise<string | null>) {
  await i18n.changeLanguage('en');
  useSettings.setState({ lang: 'en', nleFps: '30', nleFrame: '16x9' });
  useEdit.setState({
    timeline: {
      name: 'Podcast', ripple: 'all', speakers: [],
      tracks: [{ id: 't1', name: 'Voice', color: '#fff', kind: 'audio', gainDb: 0, mute: false, solo: false }],
      clips: [{ id: 'c1', trackId: 't1', assetId: 'a1', start: 0, offset: 0, duration: 4, gainDb: 0, fadeIn: 0, fadeOut: 0 }],
    },
    assets: {},
  } as never);
  const calls: { op: EditOp; apply?: (r: EditOpResult) => Promise<void> | void }[] = [];
  useEdit.setState({ runOp: vi.fn(async (op: EditOp, _label: string, apply?: (r: EditOpResult) => Promise<void> | void) => {
    calls.push({ op, apply });
    return 'job1';
  }) } as never);
  (window as { easyvoice?: unknown }).easyvoice = { platform: 'darwin', pickFolder: vi.fn(pickFolder), showInFolder: vi.fn() };
  return calls;
}

describe('ExportDialog → Premiere / After Effects', () => {
  it('asks for a folder and sends the package op with the chosen frame rate and frame size (remembered)', async () => {
    const calls = await setup(async () => '/Users/me/Exports');
    const onClose = vi.fn();
    const v = render(<ExportDialog onClose={onClose} />);
    fireEvent.click(v.getByText('Premiere / After Effects'));
    fireEvent.click(v.getByText('25'));
    fireEvent.click(v.getByText('9:16'));
    expect(v.queryByText('MP3')).toBeNull(); // gói luôn là WAV 24-bit
    await act(async () => { fireEvent.click(v.getByText('Choose folder & export')); });
    expect(calls).toHaveLength(1);
    expect(calls[0].op).toMatchObject({ op: 'nle', outDir: '/Users/me/Exports', fps: '25', width: 1080, height: 1920, targetLufs: null, srt: false });
    expect(useSettings.getState()).toMatchObject({ nleFps: '25', nleFrame: '9x16' });
    await act(async () => { await calls[0].apply?.({ dir: '/Users/me/Exports/Podcast_Evoice', stems: 1 }); });
    expect(onClose).toHaveBeenCalled();
  });

  it('does nothing when the folder picker is cancelled', async () => {
    const calls = await setup(async () => null);
    const v = render(<ExportDialog onClose={() => {}} />);
    fireEvent.click(v.getByText('Premiere / After Effects'));
    await act(async () => { fireEvent.click(v.getByText('Choose folder & export')); });
    expect(calls).toHaveLength(0);
  });
});
