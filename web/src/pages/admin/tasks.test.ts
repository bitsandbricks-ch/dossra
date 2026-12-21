import { describe, expect, it } from 'vitest';
import { describeSchedule, formatWhen, parseDaysAndTime, stateLabel, toCron } from './tasks';

describe('schedules as weekdays + time', () => {
  it('reads simple cron lines', () => {
    expect(parseDaysAndTime('0 6 * * 1')).toEqual({ days: [1], time: '06:00' });
    expect(parseDaysAndTime('30 5 * * *')).toEqual({ days: [1, 2, 3, 4, 5, 6, 0], time: '05:30' });
    expect(parseDaysAndTime('0 7 * * 1-5')).toEqual({ days: [1, 2, 3, 4, 5], time: '07:00' });
    expect(parseDaysAndTime('0 7 * * 0,6')).toEqual({ days: [6, 0], time: '07:00' });
  });

  it('leaves anything else to the cron field', () => {
    expect(parseDaysAndTime('*/5 * * * *')).toBeNull();
    expect(parseDaysAndTime('0 6 1 * *')).toBeNull();
    expect(parseDaysAndTime('0 6,18 * * 1')).toBeNull();
    expect(parseDaysAndTime(null)).toBeNull();
  });

  it('writes cron lines back', () => {
    expect(toCron({ days: [3, 1], time: '06:30' })).toBe('30 6 * * 1,3');
    expect(toCron({ days: [0, 1, 2, 3, 4, 5, 6], time: '03:15' })).toBe('15 3 * * *');
  });

  it('says when a schedule runs', () => {
    expect(describeSchedule({ cron: '0 6 * * 1', interval_seconds: null })).toBe('Montag, 06:00');
    expect(describeSchedule({ cron: '30 5 * * *', interval_seconds: null })).toBe('Täglich, 05:30');
    expect(describeSchedule({ cron: '0 7 * * 1-5', interval_seconds: null })).toBe('Mo–Fr, 07:00');
    expect(describeSchedule({ cron: '0 7 * * 1,3,5', interval_seconds: null })).toBe('Mo, Mi, Fr, 07:00');
    expect(describeSchedule({ cron: null, interval_seconds: 900 })).toBe('Alle 15 Min.');
    expect(describeSchedule({ cron: '*/5 * * * *', interval_seconds: null })).toBe('cron */5 * * * *');
  });
});

describe('job states', () => {
  it('counts the minutes to the next attempt', () => {
    const now = new Date('2026-12-21T13:00:00Z');
    expect(stateLabel('retry', '2026-12-21T13:01:30Z', now)).toEqual({ label: 'Neuer Versuch in 2 Min.', tone: 'amber' });
    expect(stateLabel('waiting_same').label).toBe('Wartet auf gleichen Auftrag');
    expect(stateLabel('merged').label).toBe('Zusammengelegt');
  });

  it('writes today and yesterday in words', () => {
    const now = new Date(2026, 11, 21, 14, 0);
    expect(formatWhen(new Date(2026, 11, 21, 6, 0).toISOString(), now)).toBe('heute 06:00');
    expect(formatWhen(new Date(2026, 11, 20, 22, 14).toISOString(), now)).toBe('gestern 22:14');
    expect(formatWhen(new Date(2026, 11, 18, 6, 0).toISOString(), now)).toBe('18.12. 06:00');
    expect(formatWhen(new Date(2026, 11, 22, 6, 0).toISOString(), now)).toBe('morgen 06:00');
  });

  it('shows schedule times in Swiss time whatever the browser says', () => {
    const now = new Date('2026-12-21T13:00:00Z');
    expect(formatWhen('2026-12-22T02:15:00Z', now, 'Europe/Zurich')).toBe('morgen 03:15');
    expect(formatWhen('2027-07-05T04:00:00Z', now, 'Europe/Zurich')).toBe('05.07. 06:00');
  });
});
