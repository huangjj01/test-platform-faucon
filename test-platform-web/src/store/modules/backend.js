import { getStoredBackendId, persistBackendId } from '@/utils/backend'

const state = {
  current: persistBackendId(getStoredBackendId())
}

const mutations = {
  SET_CURRENT: (state) => {
    state.current = persistBackendId()
  }
}

const actions = {
  setTarget({ commit, state }) {
    commit('SET_CURRENT')
    return Promise.resolve(state.current !== 'python')
  }
}

export default {
  namespaced: true,
  state,
  mutations,
  actions
}
