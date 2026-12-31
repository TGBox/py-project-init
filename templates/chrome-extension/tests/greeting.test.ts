import { describe, expect, it } from 'vitest';
import { DEFAULT_GREETING, formatGreeting, isGreetingRequest } from '../src/greeting';

describe('formatGreeting', () => {
  it('falls back to the default for missing or blank values', () => {
    expect(formatGreeting()).toBe(DEFAULT_GREETING);
    expect(formatGreeting('   ')).toBe(DEFAULT_GREETING);
  });

  it('uses the custom greeting', () => {
    expect(formatGreeting(' Moin! ')).toBe('Moin!');
  });
});

describe('isGreetingRequest', () => {
  it('accepts only the known message', () => {
    expect(isGreetingRequest({ type: 'get-greeting' })).toBe(true);
    expect(isGreetingRequest({ type: 'other' })).toBe(false);
    expect(isGreetingRequest(null)).toBe(false);
  });
});
