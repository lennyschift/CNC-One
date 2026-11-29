import { describe, it, expect } from 'vitest';
import { fristStand, tageBis } from './frist.js';

const heute = new Date(2026, 10, 29, 15, 30);

describe('Angebotsfrist', () => {
  it('zählt Kalendertage ab heute', () => {
    expect(tageBis('2026-12-02', heute)).toBe(3);
    expect(tageBis('2026-11-29', heute)).toBe(0);
    expect(tageBis('', heute)).toBeNull();
  });
  it('färbt nach Dringlichkeit', () => {
    expect(fristStand('2026-11-27', heute)).toMatchObject({ text: 'seit 2 Tagen abgelaufen', klasse: 'text-accent' });
    expect(fristStand('2026-11-29', heute)).toMatchObject({ text: 'heute fällig', klasse: 'text-accent' });
    expect(fristStand('2026-11-30', heute).klasse).toBe('text-warn');
    expect(fristStand('2026-12-10', heute)).toMatchObject({ text: 'noch 11 Tage', klasse: 'text-mute' });
    expect(fristStand('', heute)).toBeNull();
  });
});
