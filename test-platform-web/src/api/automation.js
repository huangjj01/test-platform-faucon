import request from '@/utils/request'

export function getApiCaseList(params) {
  return request({
    url: '/api/getApiCaseList',
    method: 'get',
    params
  })
}

export function addApiCase(data) {
  return request({
    url: '/api/addApiCase',
    method: 'post',
    data
  })
}

export function delApiCase(data) {
  return request({
    url: '/api/delApiCase',
    method: 'post',
    data
  })
}

export function exeTesting(data) {
  return request({
    url: '/api/exeTesting',
    method: 'post',
    data
  })
}

export function stopTesting(data) {
  return request({
    url: '/api/stopTesting',
    method: 'post',
    data
  })
}

export function singleInterfaceTest(data) {
  return request({
    url: '/api/singleInterfaceTest',
    method: 'post',
    data
  })
}

export function listReviewSkills() {
  return request({
    url: '/api/autoApi/reviewSkills',
    method: 'get'
  })
}

export function generateReviewCases(data) {
  return request({
    url: '/api/autoApi/generateReviewCases',
    method: 'post',
    data,
    timeout: 70000,
    silent: true
  })
}

export function listReviewCases(params) {
  return request({
    url: '/api/autoApi/reviewCases',
    method: 'get',
    params
  })
}

export function updateReviewCase(data) {
  return request({
    url: '/api/autoApi/reviewCase',
    method: 'post',
    data
  })
}

export function decideReviewCase(data) {
  return request({
    url: '/api/autoApi/reviewCase/decision',
    method: 'post',
    data
  })
}

export function generateCaseDraft(data) {
  return request({
    url: '/api/autoApi/generateCaseDraft',
    method: 'post',
    data,
    timeout: 70000,
    silent: true
  })
}
