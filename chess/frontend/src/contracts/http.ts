type EmptyParams = Record<string, never>;

export interface GET_api_initial_load {
  method: "GET";
  path: "/api/initial-load";
  pathParams: EmptyParams;
  queryParams: EmptyParams;
  requestHeaders: {
    "X-Request-ID"?: string;
  };
  requestBody: never;
  responseHeaders: {
    "X-Request-ID": string;
  };
  responseStatus: 200;
  responseBody: {
    status: "ready";
  };
}

export type InitialLoadResponseValidation = {
  statusCode: 200;
  body: {
    status: "ready";
  };
};

export interface CorrelationHeaderValidation {
  requestHeader: {
    "X-Request-ID"?: string;
  };
  responseHeader: {
    "X-Request-ID": string;
  };
}

export type HttpJsonSerialization = "application/json";
