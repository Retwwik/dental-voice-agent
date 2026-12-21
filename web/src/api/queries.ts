import {
  QueryClient,
  queryOptions,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { useUser } from '../auth/useSession'
import { api, read } from './client'
import { ApiError } from './errors'
import type { components } from './schema'

type Schemas = components['schemas']
export type Clinic = Schemas['ClinicOut']
export type Booking = Schemas['BookingOut']
export type Slot = Schemas['SlotOut']
export type Rule = Schemas['RuleOut']
export type StaffUser = Schemas['UserOut']
export type ApiKey = Schemas['ApiKeyOut']
export type BookingStatus = 'confirmed' | 'cancelled'

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        // Asking again does not help if the API has refused. Paused offline would look like loading.
        retry: (count, error) => count < 1 && !(error instanceof ApiError && error.status < 500),
        networkMode: 'always',
      },
      mutations: { networkMode: 'always' },
    },
  })
}

export function useClinicPath() {
  return { clinic_id: useUser().clinicId }
}

export function useClinic() {
  const path = useClinicPath()
  return useQuery({
    queryKey: ['clinic'],
    queryFn: ({ signal }) => read(api.GET('/clinics/{clinic_id}', { params: { path }, signal })),
    staleTime: 5 * 60_000,
  })
}

export interface BookingFilter {
  from: string
  to: string
  doctorId?: string | undefined
  status?: BookingStatus | undefined
}

export function useBookings(filter: BookingFilter, options: { live?: boolean; enabled?: boolean } = {}) {
  const path = useClinicPath()
  return useQuery({
    queryKey: ['bookings', filter],
    queryFn: ({ signal }) =>
      read(
        api.GET('/clinics/{clinic_id}/bookings', {
          params: {
            path,
            query: {
              from_date: filter.from,
              to_date: filter.to,
              doctor_id: filter.doctorId,
              status: filter.status,
            },
          },
          signal,
        }),
      ),
    enabled: options.enabled ?? true,
    refetchInterval: options.live ? 60_000 : false,
  })
}

export function useSchedule(doctorId: string, from: string, to: string) {
  const path = { ...useClinicPath(), doctor_id: doctorId }
  return useQuery({
    queryKey: ['schedule', doctorId, from, to],
    queryFn: ({ signal }) =>
      read(
        api.GET('/clinics/{clinic_id}/doctors/{doctor_id}/slots', {
          params: { path, query: { from_date: from, to_date: to } },
          signal,
        }),
      ),
    refetchInterval: 60_000,
  })
}

export function useRules(doctorId: string) {
  const path = { ...useClinicPath(), doctor_id: doctorId }
  return useQuery(
    queryOptions({
      queryKey: ['rules', doctorId],
      queryFn: ({ signal }) =>
        read(
          api.GET('/clinics/{clinic_id}/doctors/{doctor_id}/rules', { params: { path }, signal }),
        ),
    }),
  )
}

export function useStaff() {
  const path = useClinicPath()
  return useQuery({
    queryKey: ['users'],
    queryFn: ({ signal }) =>
      read(api.GET('/clinics/{clinic_id}/users', { params: { path }, signal })),
  })
}

export function useApiKeys() {
  const path = useClinicPath()
  return useQuery({
    queryKey: ['api-keys'],
    queryFn: ({ signal }) =>
      read(api.GET('/clinics/{clinic_id}/api-keys', { params: { path }, signal })),
  })
}

type Topic = 'clinic' | 'bookings' | 'schedule' | 'rules' | 'users' | 'api-keys'

/**
 * A change, after which the topics are fetched again. Also after a failure: a conflict usually
 * means that what is on the screen is out of date.
 */
export function useChange<Input = void, Output = unknown>(
  change: (input: Input) => Promise<Output>,
  topics: Topic[],
) {
  const queries = useQueryClient()
  return useMutation({
    mutationFn: change,
    // Inputs and results can be patients or passwords; do not keep them once unused.
    gcTime: 0,
    onSettled: () =>
      Promise.all(topics.map((topic) => queries.invalidateQueries({ queryKey: [topic] }))),
  })
}
