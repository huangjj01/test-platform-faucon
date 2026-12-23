import { getBackendOrigin, getBackendTarget } from '@/utils/backend'

const getters = {
  sidebar: state => state.app.sidebar,
  device: state => state.app.device,
  token: state => state.user.token,
  avatar: state => state.user.avatar,
  name: state => state.user.name,
  roles: state => state.user.roles,
  backendId: state => state.backend.current,
  backendLabel: state => getBackendTarget(state.backend.current).label,
  backendOrigin: () => getBackendOrigin()
}
export default getters
